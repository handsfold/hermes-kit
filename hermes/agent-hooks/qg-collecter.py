#!/usr/bin/env python3
"""Hook post_llm_call : enregistre l'etat vivant d'un topic dans qg.db.

Le pari : l'orchestrateur ne relit jamais un transcript. Il lit une ligne
par sujet. Ce hook ecrit cette ligne, a la fin de chaque tour.

Il ne fait rien d'autre : pas de LLM, pas de reseau. Il doit rester sous
50 ms, sinon il se paie sur chaque reponse.
"""
import json
import os
import re
import sqlite3
import sys
import time


def cible_du_cron(cible, origine):
    """La cible d'un rapport de tache planifiee, lue dans son job.

    Une session cron ne connait que « cron:: ». Rapports 2223 (11/10) et
    2489 (13/10, veille mail) : USER repond a un bouton, « rapport sans
    topic », alors que le job avait un topic dans `deliver` ou `origin`.
    Meme regle que cible_du_cron de scripts/qg-attente.py.
    """
    import re
    if (cible or "").startswith("telegram:") and cible.rsplit(":", 1)[-1]:
        return cible
    m = re.match(r"cron_([0-9a-f]+)_", origine or "")
    if not m:
        return cible
    try:
        d = json.load(open(os.path.expanduser("~/.hermes/cron/jobs.json")))
    except (OSError, ValueError):
        return cible
    for j in (d.get("jobs", []) if isinstance(d, dict) else d):
        if j.get("id") != m.group(1):
            continue
        dv = j.get("deliver") or ""
        if dv.startswith("telegram:") and dv.count(":") >= 2 and dv.rsplit(":", 1)[-1]:
            return dv
        o = j.get("origin") or {}
        if o.get("platform") == "telegram" and o.get("chat_id") and o.get("thread_id"):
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


def _depuis_sessions_json(sid):
    """Source de verite : le gateway persiste ici cle -> session_id + origine.

    state.db ne convient pas : depuis la v0.12.0 la colonne session_key est
    remplie pendant le tour puis remise a NULL. Lire ce fichier evite la course.
    """
    try:
        with open(SESSIONS) as f:
            d = json.load(f)
    except Exception:
        return None
    for v in (d or {}).values():
        # Depuis la mise a jour du 2026-09-18, le gateway ecrit une cle
        # "_README" dont la valeur est une chaine. Sans ce filtre, v.get()
        # levait AttributeError et le hook mourait sans rien deposer : aucun
        # rapport de topic n'est remonte au QG du 18/09 au 01/10.
        if not isinstance(v, dict):
            continue
        if v.get("session_id") != sid:
            continue
        o = v.get("origin") or {}
        return (
            str(o.get("chat_id") or ""),
            str(o.get("thread_id") or "" if o.get("thread_id") is not None else ""),
            str(v.get("session_key") or ""),
        )
    return None


def _depuis_state_db(sid):
    """Repli : parse session_key dans state.db, quand il est encore la."""
    try:
        c = sqlite3.connect(f"file:{STATE}?mode=ro", uri=True, timeout=3.0)
        r = c.execute("SELECT session_key FROM sessions WHERE id = ?", (sid,)).fetchone()
        c.close()
    except Exception:
        return "", "", ""
    if not r or not r[0]:
        return "", "", ""
    k = r[0]
    return _decoupe(k)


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


def deposer(c, sid, plat, chat, thread, dem, rep, duree):
    """Depose le tour en file d'attente, ou rafraichit celui deja en file.

    Le hook subagent_stop ne voit que les sous-agents. Un topic qui travaille
    seul et rend sa copie ne passait par aucune porte : c'est ce trou-la.
    """
    if est_muet(rep):
        trace("{} : reponse muette ({!r}), rien en file".format(sid, (rep or "")[:30]))
        return
    titre = titre_de(rep)
    src = (dem or "").strip().splitlines()[0][:60] if dem else "topic {}".format(thread)
    cible = cible_du_cron(":".join([plat or "", chat or "", thread or ""]), sid)
    if not a_un_thread(cible):
        cible = cible_parente(sid) or cible
    now = time.time()
    r = c.execute(
        "SELECT id FROM attente WHERE origine = ? AND statut = 'nouveau'", (sid,)
    ).fetchone()
    if r:
        c.execute(
            "UPDATE attente SET cree=?, titre=?, resume=?, source=?, cible=? WHERE id=?",
            (now, titre, (rep or "")[:RESUME], src, cible, r[0]),
        )
        trace("maj file id={} thread={} duree={:.0f}s {}".format(r[0], thread, duree, titre[:50]))
    else:
        c.execute(
            """INSERT INTO attente (cree, source, origine, cible, titre, resume, statut, statut_maj)
               VALUES (?,?,?,?,?,?, 'nouveau', ?)""",
            (now, src, sid, cible, titre, (rep or "")[:RESUME], now),
        )
        trace("depot file thread={} duree={:.0f}s {}".format(thread, duree, titre[:50]))
    try:
        open(MARQUEUR, "w").write(str(now))
    except Exception:
        pass


def recoller_cibles(c):
    """Redonne un sujet aux rapports deposes pendant la course ci-dessus.

    Un rapport sans cible n'est pas seulement mal range : `qg-attente relais`
    le refuse, donc la reponse de USER ne repart nulle part. On repasse dessus a
    chaque depot, quand sessions.json a fini de s'ecrire.
    """
    try:
        lignes = c.execute(
            "SELECT id, origine FROM attente "
            "WHERE statut != 'relaye' AND (cible IS NULL OR cible = '' "
            "OR cible LIKE '%::' OR cible LIKE ':%')").fetchall()
    except Exception:
        return
    for ident, origine in lignes:
        if not origine:
            continue
        try:
            ch, th, k = cle_session(origine)
        except Exception:
            continue
        if ch and th:
            cible = "{}:{}:{}".format(plateforme_depuis_cle(k) or "telegram", ch, th)
        else:
            # Sous-agent : sa ligne porte « subagent:: », le topic est chez un ancetre.
            cible = cible_parente(origine)
            if not cible:
                continue
        c.execute("UPDATE attente SET cible = ? WHERE id = ?", (cible, ident))
        trace("cible recollee id={} -> {}".format(ident, cible))


def a_un_thread(cible):
    return (cible or "").startswith("telegram:") and bool(cible.rsplit(":", 1)[-1])


def cible_parente(sid):
    """'telegram:<chat>:<thread>' du premier ancetre telegram avec thread, sinon None.

    Un sous-agent (sessions.source = 'subagent') n'a ni chat ni thread : sa
    ligne tombait en « subagent:: », irrelayable (2026-12-04, thread 4752).
    On remonte parent_session_id dans state.db, 6 niveaux au plus.
    """
    try:
        c = sqlite3.connect(f"file:{STATE}?mode=ro", uri=True, timeout=3.0)
    except Exception:
        return None
    try:
        for _ in range(6):
            r = c.execute("SELECT parent_session_id FROM sessions WHERE id = ?", (sid,)).fetchone()
            if not r or not r[0]:
                return None
            sid = r[0]
            ch, th, k = cle_session(sid)
            if ch and th and plateforme_depuis_cle(k) == "telegram":
                return "telegram:{}:{}".format(ch, th)
            r = c.execute("SELECT source, chat_id, thread_id FROM sessions WHERE id = ?",
                          (sid,)).fetchone()
            if r and r[0] == "telegram" and r[1] and r[2]:
                return "telegram:{}:{}".format(r[1], r[2])
    except Exception as e:
        trace("cible_parente a echoue sid={} : {!r}".format(sid, e))
    finally:
        c.close()
    return None


# NOTE 2026-08-28 : la fonction vj_est_ailleurs() a ete supprimee.
# Elle jetait un rapport quand USER semblait suivre le sujet en direct. En
# pratique elle a fait rater a USER cinq rapports d'affilee sur le thread 2736 :
# il ecrit dans un sujet, la reponse tombe, et le Creeper reste muet. USER a
# tranche : TOUT passe. Les doublons qu'elle etait censee eviter venaient en
# realite d'une course dans rapport.sh, corrigee ailleurs.


def cle_session(sid):
    """chat_id / thread_id / session_key pour une session donnee.

    Un echec ne doit plus disparaitre en silence dans errors.log : du 18/09
    au 01/10/2026, ce hook est mort a chaque tour sans que personne le voie.
    Il laisse desormais une trace dans qg-file.log, la ou l'on regarde.
    """
    try:
        return _cle_session(sid)
    except Exception as e:
        trace(f"cle_session a echoue sid={sid} : {e!r}")
        return "", "", ""


def _cle_session(sid):
    # Une session ouverte par le QG (qg-envoyer.sh) sur un sujet vierge porte
    # sa cle comme identifiant : tout est deja dedans, rien a chercher.
    if ":" in (sid or "") and "telegram" in sid:
        chat, thread, _ = _decoupe(sid)
        if thread:
            return chat, thread, sid
    r = _depuis_sessions_json(sid)
    if r and r[0]:
        return r
    return _depuis_state_db(sid)

def fermer_recu(sid):
    """Recu de fin (2026-10-03) : ferme le recu ouvert par injecter-regles.py.

    Pose AVANT le reste du hook, dans son propre try : si la suite plante, le
    tour a quand meme repondu, il ne doit pas etre compte comme perdu.
    """
    try:
        c = sqlite3.connect(DB, timeout=5.0)
        c.execute("UPDATE recus SET fin = ?, statut = 'fin' "
                  "WHERE session_id = ? AND statut = 'debut'", (time.time(), sid))
        c.commit()
        c.close()
    except Exception as e:
        trace("recu de fin non ecrit sid={} : {!r}".format(sid, e))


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


def main():
    if hermes_isole():
        return 0
    try:
        p = json.load(sys.stdin)
    except Exception:
        return 0
    sid = p.get("session_id") or ""
    # `hermes hooks doctor` tire un payload synthetique a chaque controle.
    # Sans ce filtre, il cree une ligne fantome sans origine dans qg.db.
    if not sid or sid.startswith("test-") or sid == "test-session":
        return 0
    fermer_recu(sid)
    # PIEGE : les hooks shell (config.yaml) recoivent la charge utile a plat
    # pour quelques cles seulement (tool_name, args, session_id). TOUT le
    # reste, dont user_message et assistant_response, est range sous "extra"
    # par agent/shell_hooks.py:_serialize_payload. Lire les deux niveaux.
    extra = p.get("extra") or {}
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
    rep = rep_full[:COUPE]
    plat = champ("platform").strip()
    chat, thread, key = cle_session(sid)
    # Course connue, vue le 2026-08-30 sur les rapports 132 a 134 : quand le
    # gateway vient de faire tourner la session, son nouvel identifiant n'est
    # pas encore ecrit dans sessions.json au moment ou ce hook part. La cible
    # tombait alors a « telegram:: », et le rapport devenait irrelayable : USER
    # repondait dans le QG, sa reponse n'avait plus de sujet ou aller.
    for _ in range(4):
        if chat and thread:
            break
        time.sleep(0.6)
        chat, thread, key = cle_session(sid)
    if not plat:
        # Le payload du hook ne porte pas toujours la plateforme. Sans elle, la
        # cible ecrite dans qg.db est ':-100...:2' : send_message la refuse.
        plat = plateforme_depuis_cle(key)
    now = time.time()
    try:
        c = sqlite3.connect(DB, timeout=5.0)
        # Lu AVANT l'insert : celui-ci ecrase derniere_activite et fausserait
        # la comparaison avec les autres sujets.
        debut_tour = 0.0
        try:
            _r = c.execute("SELECT debut FROM tours_actifs WHERE session_id = ?", (sid,)).fetchone()
            if _r and _r[0]:
                debut_tour = float(_r[0])
        except Exception:
            pass
        c.execute("""INSERT INTO topics
              (session_id, platform, chat_id, thread_id, session_key,
               premier_vu, derniere_activite, tours, dernier_message, derniere_reponse)
            VALUES (?,?,?,?,?,?,?,1,?,?)
            ON CONFLICT(session_id) DO UPDATE SET
               platform = CASE WHEN excluded.platform != '' THEN excluded.platform ELSE topics.platform END,
               chat_id = CASE WHEN excluded.chat_id != '' THEN excluded.chat_id ELSE topics.chat_id END,
               thread_id = CASE WHEN excluded.thread_id != '' THEN excluded.thread_id ELSE topics.thread_id END,
               session_key = CASE WHEN excluded.session_key != '' THEN excluded.session_key ELSE topics.session_key END,
               derniere_activite = excluded.derniere_activite,
               tours = topics.tours + 1,
               dernier_message = excluded.dernier_message,
               derniere_reponse = excluded.derniere_reponse
        """, (sid, plat, chat, thread, key, now, now, dem, rep))
        duree = now - debut_tour if debut_tour else 0.0
        if thread == QG_THREAD:
            trace("ignore: topic du QG lui-meme")
        elif not rep_full and duree < DUREE_MINI_S:
            trace("ignore: reponse vide, tour court thread={}".format(thread))
        elif not rep_full:
            # Un tour long sans texte capture reste un travail fini. Le laisser
            # tomber, c'est le trou qu'on vient de boucher pour les sous-agents.
            trace("depot sans texte thread={} duree={:.0f}s".format(thread, duree))
            deposer(c, sid, plat, chat, thread, dem,
                    "Tour termine sans reponse capturee. Demande : {}".format(dem or "inconnue"),
                    duree)
        elif duree < DUREE_MINI_S:
            trace("ignore: tour court {:.0f}s < {:.0f}s thread={}".format(duree, DUREE_MINI_S, thread))
        else:
            deposer(c, sid, plat, chat, thread, dem, rep_full, duree)
        c.execute("DELETE FROM tours_actifs WHERE session_id = ?", (sid,))
        recoller_cibles(c)
        c.commit()
        c.close()
    except Exception as e:
        # Un hook ne doit jamais casser un tour de conversation : on rattrape
        # tout. Mais se taire en rattrapant, c'est se rendre aveugle. Le
        # collecteur a tourne des jours sans deposer sans qu'on sache pourquoi.
        trace("PLANTAGE {}: {}".format(type(e).__name__, e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
