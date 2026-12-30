#!/usr/bin/env python3
"""Collecte QG : dépôt durable, puis projection et rattachement rejouables."""
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from sinfano import charge_sinfano

def cible_du_cron(cible, origine, jobs=None):
    """La cible d'un rapport de tache planifiee, lue dans son job.

    Une session cron ne connait que « cron:: ». Rapports 2223 (11/10) et
    2489 (13/10, veille mail) : USER repond a un bouton, « rapport sans
    topic », alors que le job avait un topic dans `deliver` ou `origin`.
    Meme regle que cible_du_cron de scripts/qg-attente.py.
    """
    if a_un_thread(cible):
        return cible
    m = re.match(r"cron_([0-9a-f]+)_", origine or "")
    if not m:
        return cible
    for j in jobs if jobs is not None else lire_crons():
        if j.get("id") != m.group(1):
            continue
        dv = j.get("deliver")
        if a_un_thread(dv):
            return dv
        o = j.get("origin")
        if isinstance(o, dict) and o.get("platform") == "telegram" and o.get("chat_id") and o.get("thread_id"):
            return "telegram:{}:{}".format(o["chat_id"], o["thread_id"])
    return cible

DB = os.environ.get("QG_DB", os.path.expanduser("~/.hermes/qg.db"))
JOURNAL = os.path.expanduser("~/.hermes/qg-file.log")
QG_THREAD = "2923"
# Seuil de depot. 0 : USER veut TOUT voir passer, sans arbitrage de duree.
# La duree etait un mauvais indicateur de "il s'est passe quelque chose" et
# lui a fait rater des rapports le 2026-08-27. Le filtre a ete retire.
DUREE_MINI_S = 0.0
TITRE = 90
RESUME = 3000
MARQUEUR = "/tmp/qg-attente-maj"
STATE = os.environ.get("QG_STATE_DB", os.path.expanduser("~/.hermes/state.db"))
COUPE = 400


SESSIONS = os.path.expanduser("~/.hermes/sessions/sessions.json")


def lire_crons():
    try:
        with open(os.path.expanduser("~/.hermes/cron/jobs.json")) as f:
            data = json.load(f)
        jobs = data.get("jobs", []) if isinstance(data, dict) else data
        return [job for job in jobs if isinstance(job, dict)]
    except (OSError, ValueError, TypeError):
        return []


class Origines:
    """Un seul instantané sessions.json, indexé par id, par appel ou cycle."""

    def __init__(self):
        self.sessions = {}
        try:
            with open(SESSIONS) as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if not isinstance(v, dict) or not isinstance(v.get("session_id"), str):
                        continue  # notamment _README
                    o = v.get("origin")
                    if not isinstance(o, dict) or not o.get("chat_id"):
                        continue
                    key = str(v.get("session_key") or k)
                    plat = str(o.get("platform") or plateforme_depuis_cle(key))
                    item = (str(o["chat_id"]), str(o.get("thread_id") or ""), key, plat)
                    sid = v["session_id"]
                    if sid in self.sessions:
                        precedent = self.sessions[sid]
                        # Les alias avec le même chat/fil mais une autre clé
                        # sont compatibles. En cas de conflit, ne pas router.
                        if not precedent or (*precedent[:2], precedent[3]) != (*item[:2], item[3]):
                            item = None
                    self.sessions[sid] = item
        except (OSError, ValueError):
            pass
        self.memo = {}

    def __enter__(self):
        try:
            self.state = sqlite3.connect(Path(STATE).absolute().as_uri() + "?mode=ro",
                                         uri=True, timeout=0)
        except sqlite3.Error:
            self.state = None
        return self

    def __exit__(self, *_):
        if self.state is not None:
            self.state.close()

    def etat(self, sid):
        if sid not in self.memo:
            try:
                row = self.state.execute(
                    "SELECT session_key, parent_session_id, source, chat_id, thread_id "
                    "FROM sessions WHERE id=?", (sid,)).fetchone() if self.state else None
            except sqlite3.OperationalError as exc:
                if occupee(exc):
                    return (None,) * 5  # la source est relue au prochain cycle
                raise
            self.memo[sid] = row or (None,) * 5
        return self.memo[sid]

    def session(self, sid):
        if sid in self.sessions:
            return self.sessions[sid] or ("", "", "", "")
        if sid.startswith("agent:") and plateforme_depuis_cle(sid) == "telegram":
            return (*_decoupe(sid), "telegram")
        k, _, source, chat, thread = self.etat(sid)
        if source == "telegram" and chat and thread:
            return str(chat), str(thread), k or "", source
        return (*_decoupe(k or ""), plateforme_depuis_cle(k))

    def parent(self, sid):
        for _ in range(6):
            sid = self.etat(sid)[1]
            if not sid:
                break
            ch, th, _, plat = self.session(sid)
            cible = f"{plat}:{ch}:{th}"
            if a_un_thread(cible):
                return cible
        return None

    def route_session(self, sid, plat=""):
        """Résout le fil par cette session ou sa lignée, sans lire les jobs."""
        ch, th, k, prouvee = self.session(sid)
        # Une plateforme fournie seule n'est pas une preuve de destination.
        if not prouvee:
            ch = th = ""
        plat = prouvee or plat
        cible = f"{plat}:{ch}:{th}"
        if not a_un_thread(cible):
            cible = self.parent(sid) or cible
        return plat, ch, th, k, cible


def _decoupe(k):
    """Extrait chat_id et thread_id d'une cle 'agent:main:telegram:group:<chat>:<thread>'."""
    parts = k.split(":")
    chat = thread = ""
    if "telegram" in parts:
        i = parts.index("telegram")
        reste = parts[i + 1:]
        if reste and reste[0] in ("group", "dm", "channel"):
            reste = reste[1:]
        if reste:
            chat = reste[0]
        if len(reste) > 1:
            thread = reste[1]
    return chat, thread, k


PLATEFORMES = ("telegram", "discord", "slack", "signal", "matrix", "whatsapp", "feishu", "yuanbao")


def plateforme_depuis_cle(key):
    """'agent:main:telegram:group:-100...:2' -> 'telegram'."""
    for part in (key or "").split(":"):
        if part in PLATEFORMES:
            return part
    return ""


def trace(msg):
    """Un rejet silencieux est un bug invisible. Tout passage laisse une ligne."""
    try:
        with open(JOURNAL, "a") as f:
            f.write("{} {}\n".format(time.strftime("%F %T"), msg))
    except Exception:
        pass


# Phrase d'attente que l'agent ecrit avant de travailler (« Je regarde X,
# puis je te reponds. Compte 10 minutes. »). La reponse arrive apres, dans le
# meme texte. Le titre la prenait : 9 rapports sur 25 au 13/10/2026 portaient
# une annonce au lieu du resultat, dont 1 en anglais.
_ANNONCE = re.compile(
    r"^(Je |J'|I |I'm |Let me )\S.*?"
    r"(\bpuis\b|d'abord|maintenant|avant de|[Cc]ompte|minutes?\b|\bthen\b|\bbefore\b|\bfirst\b)")
# Deux textes colles sans espace par l'ancien proxy : « reponds.Voici ».
_COLLE = re.compile(r"(?<=[a-zà-ÿ][.!?])(?=[A-ZÀ-Ý«])")


def titre_de(rep):
    """La premiere ligne qui porte du sens, pour la pastille.

    Saute les phrases d'attente du debut, tant qu'il reste autre chose apres.
    """
    lignes = []
    for ligne in _COLLE.sub("\n", rep or "").splitlines():
        t = ligne.strip().lstrip("#*-> ").strip()
        if len(t) >= 8 and not t.startswith("MEDIA:"):
            lignes.append(t)
    while len(lignes) > 1 and _ANNONCE.match(lignes[0]):
        lignes.pop(0)
    if lignes:
        return lignes[0].replace("**", "").replace("`", "")[:TITRE]
    return (rep or "").strip()[:TITRE] or "Reponse"


# Hermes : une tache planifiee qui n'a rien a dire repond « [SILENT] ». Le
# gateway la tait, le collecteur la deposait quand meme : USER recevait un
# rapport « silence » (2540, 1688, 2026-10-13). Memes marqueurs que
# gateway/response_filters.py.
MARQUEURS_MUETS = {"[SILENT]", "SILENT", "NO_REPLY", "NO REPLY", "[静默]", "静默", "[沉默]", "沉默"}


def est_muet(rep):
    t = (rep or "").strip()
    if not t:
        return True
    if t.strip(" .!*_`").upper() in MARQUEURS_MUETS:
        return True
    if any(t.startswith(m) for m in MARQUEURS_MUETS if m.startswith("[")):
        return True
    # Marqueur seul sur la derniere ligne : meme regle que le planificateur
    # de cron (rapport 4473, 2026-10-25 : explication puis « [SILENT] »).
    derniere = t.splitlines()[-1].strip(" .!*_`").upper()
    return derniere in MARQUEURS_MUETS


def a_un_thread(cible):
    parts = cible.split(":") if isinstance(cible, str) else []
    return len(parts) == 3 and parts[0] == "telegram" and bool(parts[1] and parts[2])


def route_complete(route):
    plat, chat, thread, _, cible = route
    return a_un_thread(cible) or bool(plat and plat != "telegram" and chat and thread)


def cible_parente(sid):
    with Origines() as origines:
        return origines.parent(sid)


def deposer(c, sid, plat, chat, thread, dem, rep, duree):
    if est_muet(rep):
        trace(f"{sid} : reponse muette, rien en file")
        return None
    cible = cible_du_cron(f"{plat}:{chat}:{thread}", sid)
    if not a_un_thread(cible):
        cible = cible_parente(sid) or cible
    return inserer_rapport(c, sid, (plat, chat, thread, "", cible), dem,
                           rep[:RESUME], titre_de(rep), time.time())


def inserer_rapport(c, sid, route, dem, resume, titre, now):
    plat, chat, thread, _, cible = route
    statut = "nouveau" if a_un_thread(cible) or (chat and thread and plat != "telegram") else "a_rattacher"
    # Ne pas écraser le rapport d'un autre producteur ni le texte d'un tour
    # déjà accepté. Les rejeux sont arrêtés par qg_collecte_evenements.
    source = dem.splitlines()[0][:60] if dem else f"topic {thread}"
    return c.execute(
        """INSERT INTO attente (cree, source, origine, cible, titre, resume, statut, statut_maj)
           VALUES (?,?,?,?,?,?,?,?)""",
        (now, source, sid, cible, titre, resume, statut, now)).lastrowid


# Index partiel + pagination par id, sans parcourir les rapports historiques résolus.
ORPHELIN = """statut != 'relaye' AND origine IS NOT NULL AND origine != ''
    AND (cible IS NULL OR cible = '' OR cible LIKE '%::' OR cible LIKE ':%'
         OR cible LIKE 'telegram::%' OR cible LIKE '%:')"""
LOT = 128
PAGES = 32


def recoller_lot(c, origines, apres):
    lignes = c.execute(
        f"SELECT id, origine, cible, statut FROM attente WHERE {ORPHELIN} AND id>? ORDER BY id LIMIT ?",
        (apres, LOT)).fetchall()
    modifies = 0
    for ident, sid, avant, statut in lignes:
        # L'idempotence ne prouve pas le fil. Aucun rapport déjà en base
        # ne peut prendre la destination actuelle du job.
        plat, ch, th, key, cible = origines.route_session(sid)
        if not route_complete((plat, ch, th, key, cible)):
            continue
        collecte = c.execute("SELECT 1 FROM qg_collecte_evenements WHERE rapport=?", (ident,)).fetchone()
        if collecte and plat == "telegram" and th == QG_THREAD:
            statut_apres = "rejete" if statut == "a_rattacher" else statut
        else:
            statut_apres = "nouveau" if statut == "a_rattacher" else statut
        modifies += c.execute(
            """UPDATE attente SET cible=?, statut=?,
               statut_maj=CASE WHEN statut!=? THEN ? ELSE statut_maj END
               WHERE id=? AND cible IS ? AND statut=?""",
            (cible, statut_apres, statut_apres, time.time(), ident, avant, statut)).rowcount
        if collecte and ch and th:
            c.execute("""UPDATE topics SET platform=?, chat_id=?, thread_id=?, session_key=?
                         WHERE session_id=? AND coalesce(thread_id,'')=''""",
                      (plat, ch, th, key, sid))
    return (lignes[-1][0] if len(lignes) == LOT else 0), modifies


def recoller_cibles(c):
    """Compatibilité du banc direct : un cycle en connexion fournie."""
    c.execute(COLLECTE_EVENEMENTS)
    with Origines() as origines:
        apres = 0
        for _ in range(PAGES):
            apres, _ = recoller_lot(c, origines, apres)
            if not apres:
                break


def hermes_isole():
    # Un Hermes lance avec un autre HERMES_HOME (banc d'essai, test a blanc)
    # n'est pas une conversation de USER : rien ne part dans sa file.
    # Ne le 2026-10-25 : le banc cascade-bench a depose le rapport 4377
    # (faux brouillon de mail a Watsons), que USER a pris pour une consigne.
    h = os.environ.get("HERMES_HOME", "").strip()
    if not h:
        return False
    return os.path.realpath(os.path.expanduser(h)) != os.path.realpath(
        os.path.expanduser("~/.hermes"))


def evenement(p):
    if not isinstance(p, dict):
        return None
    sid = p.get("session_id")
    # `hermes hooks doctor` envoie un payload synthétique.
    if not isinstance(sid, str) or not sid or sid.startswith("test-"):
        return None
    # PIEGE : les hooks shell (config.yaml) recoivent la charge utile a plat
    # pour quelques cles seulement (tool_name, args, session_id). TOUT le
    # reste, dont user_message et assistant_response, est range sous "extra"
    # par agent/shell_hooks.py:_serialize_payload. Lire les deux niveaux.
    raw_extra = p.get("extra")
    extra = raw_extra if isinstance(raw_extra, dict) else {}
    def champ(nom):
        v = p.get(nom)
        if v is None:
            v = extra.get(nom)
        # PIEGE (2026-08-31) : un message multimodal (photo + legende) arrive
        # sous forme de LISTE de blocs, pas de chaine. Le .strip() plus bas
        # levait alors AttributeError, le hook sortait en 1, et le rapport du
        # tour n'etait jamais collecte : le sujet paraissait mort cote QG.
        if isinstance(v, list):
            morceaux = []
            for bloc in v:
                if isinstance(bloc, str):
                    morceaux.append(bloc)
                elif isinstance(bloc, dict):
                    t = bloc.get("text") or bloc.get("content") or ""
                    if isinstance(t, str) and t:
                        morceaux.append(t)
                    elif bloc.get("type") in ("image", "image_url"):
                        morceaux.append("[image]")
            v = " ".join(morceaux)
        if not isinstance(v, str):
            v = "" if v is None else str(v)
        return v
    dem = champ("user_message").strip()[:COUPE]
    rep_full = champ("assistant_response").strip()
    plat = champ("platform").strip()
    turn_id = champ("turn_id") or champ("task_id")
    # Les anciens appelants sans identifiant stable ne peuvent distinguer deux
    # répétitions bit pour bit. Le gateway de production fournit turn_id.
    identite = [sid, turn_id] if turn_id else [sid, plat, dem, rep_full]
    eid = hashlib.sha256(json.dumps(identite).encode()).hexdigest()
    # Sinfano : cette file est relue par des modeles ChatGPT ; on ferme le tour, sans garder un mot.
    if charge_sinfano(p):
        return dict(id=eid, sid=sid, plat=plat, dem="", rep="", muet=True, titre="", now=time.time(), sinfano=True)
    muet = est_muet(rep_full)
    return dict(id=eid, sid=sid, plat=plat, dem=dem, rep=rep_full[:RESUME],
                muet=muet, titre=titre_de(rep_full) if not muet else "", now=time.time())


COLLECTE_EVENEMENTS = """CREATE TABLE IF NOT EXISTS qg_collecte_evenements (
    id TEXT PRIMARY KEY, rapport INTEGER
) WITHOUT ROWID"""
SPOOL = Path(DB).with_name("qg-collecte.d")


def ouvrir(timeout):
    c = sqlite3.connect(Path(DB).absolute().as_uri() + "?mode=rw", uri=True, timeout=timeout)
    try:
        c.execute("PRAGMA synchronous=FULL")
    except BaseException:
        c.close()
        raise
    return c


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def dossier_file():
    SPOOL.mkdir(mode=0o700, exist_ok=True)
    if SPOOL.is_symlink() or SPOOL.stat().st_mode & 0o077:
        raise OSError("qg-collecte.d doit être un dossier privé, pas un lien")
    # Aussi lorsque deux hooks créent le dossier en même temps.
    sync_dir(SPOOL.parent)


def mettre_en_file(e):
    # La reprise ne voit que le fichier final. Un arrêt avant le rename peut
    # laisser un .tmp non accepté, invisible à la reprise.
    dossier_file()
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=SPOOL,
                                     prefix=".e-", suffix=".tmp", delete=False) as f:
        json.dump(e, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    dest = SPOOL / (f"{e['now']:020.6f}-" + Path(f.name).stem[3:] + ".json")
    os.replace(f.name, dest)
    sync_dir(SPOOL)
    return dest


def signaler():
    try:
        with open(MARQUEUR, "w") as f:
            f.write(str(time.time()))
    except OSError:
        pass  # les lecteurs interrogent aussi qg.db directement


def appliquer(c, e, route):
    sid, now, dem, resume = (e[k] for k in ("sid", "now", "dem", "rep"))
    plat, chat, thread, key, _ = route
    with c:
        c.execute("BEGIN IMMEDIATE")
        if e.get("sinfano"):
            c.execute("UPDATE recus SET fin=?, statut='fin' WHERE session_id=? AND statut='debut' "
                      "AND (debut IS NULL OR debut<=?)", (now, sid, now))
            c.execute("DELETE FROM tours_actifs WHERE session_id=? AND debut<=?", (sid, now))
            return None
        deja = c.execute("SELECT rapport FROM qg_collecte_evenements WHERE id=?", (e["id"],)).fetchone()
        if deja:
            return deja[0]
        debut = c.execute("SELECT debut FROM tours_actifs WHERE session_id=?", (sid,)).fetchone()
        debut = debut[0] if debut else None
        rep = resume[:COUPE]
        c.execute("""INSERT INTO topics
              (session_id, platform, chat_id, thread_id, session_key,
               premier_vu, derniere_activite, tours, dernier_message, derniere_reponse)
            VALUES (?,?,?,?,?,?,?,1,?,?)
            ON CONFLICT(session_id) DO UPDATE SET
               platform = CASE WHEN excluded.platform != '' AND (platform='' OR excluded.derniere_activite>=derniere_activite) THEN excluded.platform ELSE platform END,
               chat_id = CASE WHEN excluded.chat_id != '' AND (chat_id='' OR excluded.derniere_activite>=derniere_activite) THEN excluded.chat_id ELSE chat_id END,
               thread_id = CASE WHEN excluded.thread_id != '' AND (thread_id='' OR excluded.derniere_activite>=derniere_activite) THEN excluded.thread_id ELSE thread_id END,
               session_key = CASE WHEN excluded.session_key != '' AND (session_key='' OR excluded.derniere_activite>=derniere_activite) THEN excluded.session_key ELSE session_key END,
               derniere_activite = MAX(derniere_activite, excluded.derniere_activite),
               tours = topics.tours + 1,
               dernier_message = CASE WHEN excluded.derniere_activite>=derniere_activite THEN excluded.dernier_message ELSE dernier_message END,
               derniere_reponse = CASE WHEN excluded.derniere_activite>=derniere_activite THEN excluded.derniere_reponse ELSE derniere_reponse END
        """, (sid, plat, chat, thread, key, now, now, dem, rep))
        duree = now - debut if debut and debut <= now else 0.0
        rapport = None
        if thread == QG_THREAD:
            trace("ignore: topic du QG lui-même")
        elif (not e["muet"] or not resume) and duree >= DUREE_MINI_S:
            if resume:
                titre = e["titre"] if "titre" in e else titre_de(resume)
            else:
                resume = f"Tour termine sans reponse capturee. Demande : {dem or 'inconnue'}"
                titre = titre_de(resume)
            rapport = inserer_rapport(c, sid, route, dem, resume, titre, now)
        elif e["muet"]:
            trace("ignore: reponse muette")
        # Un événement ancien ne ferme ni le reçu ni le tour d'un nouveau départ.
        if not debut or debut <= now:
            c.execute("UPDATE recus SET fin=?, statut='fin' WHERE session_id=? AND statut='debut' "
                      "AND (debut IS NULL OR debut<=?)", (now, sid, now))
            c.execute("DELETE FROM tours_actifs WHERE session_id=? AND debut<=?", (sid, now))
        c.execute("INSERT INTO qg_collecte_evenements VALUES (?,?)", (e["id"], rapport))
    return rapport


def terminer(c, e, route, fichier):
    rapport = appliquer(c, e, route)
    if rapport is not None:
        signaler()
        trace(f"depot file id={rapport}")
    fichier.unlink(missing_ok=True)  # après commit FULL ; même s'il réapparaît, idempotent


def preparer():
    dossier_file()
    with closing(ouvrir(1.0)) as c, c:
        c.execute(COLLECTE_EVENEMENTS)
        c.execute("CREATE INDEX IF NOT EXISTS idx_qg_collecte_rapport ON qg_collecte_evenements(rapport)")
        c.execute(f"CREATE INDEX IF NOT EXISTS idx_qg_collecte_orphelins ON attente(id) WHERE {ORPHELIN}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_qg_collecte_recus ON recus(session_id, debut) WHERE statut='debut'")
        c.execute("CREATE TABLE IF NOT EXISTS qg_collecte_curseur (id INTEGER PRIMARY KEY CHECK(id=1), apres INTEGER NOT NULL)")


def reprendre(recoller=True):
    from fcntl import LOCK_EX, LOCK_NB, flock

    dossier_file()
    with os.fdopen(os.open(SPOOL / ".worker", os.O_WRONLY | os.O_CREAT, 0o600), "w") as lock:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            return
        with closing(ouvrir(.1)) as c, Origines() as origines:
            # Parcours borné pour une reprise : les noms ordonnent les dépôts.
            for fichier in sorted(SPOOL.glob("*.json"))[:LOT]:
                try:
                    with fichier.open(encoding="utf-8") as f:
                        e = json.load(f)
                except FileNotFoundError:  # le hook synchrone a pu finir en parallèle
                    continue
                except (ValueError, OSError) as exc:
                    trace(f"evenement illisible garde en file : {type(exc).__name__}")
                    continue
                route = e.get("route")
                if not route or not route_complete(route):
                    route = origines.route_session(e["sid"], e["plat"])
                terminer(c, e, route, fichier)
            if not recoller:
                return
            for _ in range(PAGES):
                with c:
                    c.execute("BEGIN IMMEDIATE")
                    r = c.execute("SELECT apres FROM qg_collecte_curseur WHERE id=1").fetchone()
                    apres, modifies = recoller_lot(c, origines, r[0] if r else 0)
                    c.execute("INSERT INTO qg_collecte_curseur VALUES (1,?) ON CONFLICT(id) DO UPDATE SET apres=excluded.apres", (apres,))
                if modifies:
                    signaler()
                    trace(f"cibles recollees : {modifies}")
                if not apres:
                    break


def occupee(exc):
    return getattr(exc, "sqlite_errorcode", 0) & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def main():
    if hermes_isole():
        return 0
    try:
        if sys.argv[1:] == ["--prepare"]:
            preparer()
        elif sys.argv[1:] == ["--drain"]:
            reprendre()
        elif sys.argv[1:] == ["--drain-pending"]:
            reprendre(recoller=False)
        elif not sys.argv[1:]:
            try:
                e = evenement(json.load(sys.stdin))
            except ValueError:
                return 0
            if e is None:
                return 0
            # Prendre la preuve avant publication : le drain ne doit pas
            # remplacer une destination connue par les réglages du lendemain.
            try:
                with Origines() as origines:
                    plat, chat, thread, key, cible = origines.route_session(e["sid"], e["plat"])
                    route = (plat, chat, thread, key, cible_du_cron(cible, e["sid"]))
            except sqlite3.Error as exc:
                trace(f"origine differee : {getattr(exc, 'sqlite_errorname', type(exc).__name__)}")
                route = (e["plat"], "", "", "", f"{e['plat']}::")
            e["route"] = route
            fichier = mettre_en_file(e)
            # Aucune attente sur un verrou SQLite, aucun ancien rapport ici.
            try:
                with closing(ouvrir(0)) as c:
                    terminer(c, e, route, fichier)
            except sqlite3.Error as exc:
                trace(f"depot differe : {type(exc).__name__} ({getattr(exc, 'sqlite_errorname', '')})")
                if not occupee(exc):
                    print("qg-collecter : projection differee, événement conservé", file=sys.stderr)
        else:
            return 2
    except sqlite3.Error as exc:
        if sys.argv[1:] in (["--drain"], ["--drain-pending"]) and occupee(exc):
            trace("reprise differee : qg.db occupee")
            return 0
        print(f"qg-collecter : erreur SQLite ({getattr(exc, 'sqlite_errorname', '')})", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"qg-collecter : erreur d'E/S ({exc.errno})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
