"""Plugin Hermes « goal-preuve » (2026-10-13) : les 5 regles des /goal.

Demande de USER (rapport 2495) : un agent qui poursuit un objectif ne doit plus
pouvoir dire « termine » sans preuve. Le coeur n'est pas touche : on enveloppe
quatre points de ``hermes_cli.goals`` au chargement, chacun prudent (s'il
manque, on journalise et on laisse le comportement d'origine).

1. Preuve par commande : ``GoalManager.set`` ajoute d'office une gate
   ``verif_progress.py <PROGRESS.md>`` ; le prompt de depart explique le format.
2. PROGRESS.md : la gate echoue tant qu'une case ``- [ ]`` reste ouverte,
   qu'il n'y a pas de preuve, ou qu'une preuve echoue.
3. Verificateur neuf : quand le juge dit « done », un ``claude -p`` sans
   historique, en lecture seule, relit le travail et rend VERDICT OK ou KO.
   KO = le goal repart avec ses raisons comme consigne.
4. Juge Haiku seulement si le goal a des gates ; sinon le juge par defaut
   (le modele principal, le juge fort).
5. Limites dures : 2 tours sans aucun changement (PROGRESS.md + etat du
   Dossier) = pause ; depense du topic depuis le debut du goal au-dela du
   plafond = pause. Le plafond de tours est ``goals.max_turns`` (config).

``[libre]`` dans le texte du goal desactive les regles 1, 2, 3 et 5 (pas de
fichier a produire, ex. une veille).

Reglages facultatifs : ``~/.hermes/goal-preuve.json``
(``plafond_usd``, ``tours_sans_changement``, ``modele_juge``,
``fournisseur_juge``, ``modele_verificateur``, ``verificateur``).
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

ICI = Path(__file__).resolve().parent
SCRIPT = ICI / "verif_progress.py"
MARQUEUR = "verif_progress.py"
LIBRE = "[libre]"

DEFAUTS = {
    "plafond_usd": 40.0,
    "tours_sans_changement": 2,
    "fournisseur_juge": "routeur",
    "modele_juge": "claude-haiku-5-5",
    "modele_verificateur": "sonnet",
    "verificateur": True,
    "delai_verificateur_s": 900,
}

_local = threading.local()
_kick_par_goal: dict[str, str] = {}


def _home() -> Path:
    return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")).expanduser()


def reglages() -> dict:
    r = dict(DEFAUTS)
    try:
        r.update(json.loads((_home() / "goal-preuve.json").read_text()))
    except FileNotFoundError:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.warning("goal-preuve: goal-preuve.json illisible (%s), valeurs par defaut", exc)
    return r


def _journal(msg: str) -> None:
    try:
        with open(_home() / "goal-preuve.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:  # noqa: BLE001
        pass


def dossier_goal(session_id: str) -> Path:
    sur = re.sub(r"[^A-Za-z0-9_.-]", "_", str(session_id or "sans-session"))
    return _home() / "goals" / sur


def chemin_progress(session_id: str) -> Path:
    return dossier_goal(session_id) / "PROGRESS.md"


def commande_gate(progress: Path) -> str:
    return f"/usr/bin/python3 {SCRIPT} {progress}"


def est_libre(goal: str) -> bool:
    return LIBRE in (goal or "").lower()


def a_notre_gate(state) -> bool:
    return any(MARQUEUR in (getattr(g, "command", "") or "") for g in (getattr(state, "gates", None) or []))


def _etat_plugin(session_id: str) -> dict:
    try:
        return json.loads((dossier_goal(session_id) / "etat.json").read_text())
    except Exception:  # noqa: BLE001
        return {}


def _sauver_etat_plugin(session_id: str, etat: dict) -> None:
    d = dossier_goal(session_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1))


# ── Regle 1 : note de depart ─────────────────────────────────────────

NOTE_DEPART = """

[Regles de ce goal]
1. Avant tout, cree {progress} :
   # Objectif / ## Reste (une case `- [ ]` par tache concrete) / ## Preuve (lignes `$ commande` qui echouent si ce n'est pas fait) / `Dossier: <chemin absolu du travail>`.
   Chaque case est UNE phrase simple en francais, 15 mots au plus, sans jargon ni chemin de fichier : USER les lit sur son telephone pour juger si l'etape sert. Mets-les dans l'ordre ou tu les fais, toutes, des le depart.
2. Coche `[x]` seulement ce qui est vraiment fait. Une etape ajoutee en route s'ajoute comme case. Le goal ne peut pas finir tant qu'une case est ouverte ou qu'une preuve echoue.
3. A la fin, un verificateur neuf relit le travail : pas de fonction vide, de test saute ni de resultat invente."""


def note_depart(progress: Path) -> str:
    return NOTE_DEPART.format(progress=progress)


# ── Regle 5 : empreinte et depense ───────────────────────────────────

def _dossier_travail(progress: Path) -> Path | None:
    try:
        for ligne in progress.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\s*Dossier\s*:\s*(.+?)\s*$", ligne, re.I)
            if m:
                p = Path(m.group(1).strip().strip("`")).expanduser()
                return p if p.is_dir() else None
    except Exception:  # noqa: BLE001
        pass
    return None


def _git(dossier: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(dossier), *args], capture_output=True, text=True,
                              timeout=30, check=False).stdout
    except Exception:  # noqa: BLE001
        return ""


def empreinte(progress: Path) -> str:
    """Change des que PROGRESS.md ou le contenu du Dossier change."""
    h = hashlib.sha256()
    try:
        h.update(progress.read_bytes())
    except Exception:  # noqa: BLE001
        h.update(b"(absent)")
    dossier = _dossier_travail(progress)
    if dossier is not None:
        if _git(dossier, "rev-parse", "--is-inside-work-tree").strip() == "true":
            h.update(_git(dossier, "rev-parse", "HEAD").encode())
            h.update(_git(dossier, "status", "--porcelain").encode())
            h.update(_git(dossier, "diff", "HEAD").encode())
            for nom in _git(dossier, "ls-files", "--others", "--exclude-standard").splitlines()[:5000]:
                try:
                    st = os.stat(dossier / nom)
                    h.update(f"{nom}:{st.st_size}:{st.st_mtime_ns}".encode())
                except OSError:
                    pass
        else:
            n = 0
            for racine, reps, fichiers in os.walk(dossier):
                reps[:] = [r for r in reps if r not in {".git", "node_modules", "__pycache__", ".venv", "venv"}]
                for nom in sorted(fichiers):
                    try:
                        st = os.stat(os.path.join(racine, nom))
                        h.update(f"{racine}/{nom}:{st.st_size}:{st.st_mtime_ns}".encode())
                    except OSError:
                        pass
                    n += 1
                    if n > 5000:
                        break
    return h.hexdigest()


def _topic_de_session(session_id: str) -> str | None:
    try:
        con = sqlite3.connect(f"file:{_home() / 'state.db'}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute("select thread_id from sessions where id=?", (session_id,)).fetchone()
        finally:
            con.close()
        return str(row[0]) if row and row[0] else None
    except Exception:  # noqa: BLE001
        return None


def depense_topic(topic: str, depuis: float, fichier: Path | None = None) -> float:
    """Somme de cout_usd (equivalent API) des tours du topic depuis ``depuis`` (epoch)."""
    fichier = fichier or (_home() / "proxy-usage.jsonl")
    total = 0.0
    try:
        with open(fichier, encoding="utf-8", errors="replace") as f:
            for ligne in f:
                if f'"{topic}"' not in ligne:
                    continue
                try:
                    d = json.loads(ligne)
                    if str(d.get("topic")) != str(topic):
                        continue
                    ts = datetime.fromisoformat(d["ts"].replace("Z", "+00:00")).timestamp()
                except Exception:  # noqa: BLE001
                    continue
                if ts >= depuis:
                    total += float(d.get("cout_usd") or 0)
    except FileNotFoundError:
        pass
    return total



# ── Historique des tours et obstacles (2026-10-13) ───────────────────
# Demande de USER : voir chaque tour d'un goal, et ne jamais laisser l'agent
# bruler des tours sur un captcha, un acces refuse ou une connexion coupee.
# Il faut etre prevenu et regler l'obstacle avant de continuer.

OBSTACLES = {
    "captcha": re.compile(r"captcha|verify to continue|are you a robot|unusual traffic|"
                          r"slide to verify|challenge-platform|滑块|验证码", re.I),
    "acces refuse": re.compile(r"403 forbidden|\b429\b|too many requests|access denied|"
                               r"rate.?limit(ed| exceeded)", re.I),
    "connexion coupee": re.compile(r"connection (refused|reset|timed out)|read timed out|econnreset|"
                                   r"network is unreachable|name or service not known|"
                                   r"temporary failure in name resolution", re.I),
    "compte deconnecte": re.compile(r"login required|please (log|sign) in|session (has )?expired|"
                                    r"401 unauthorized|not logged in", re.I),
}
MOTS_OBSTACLE = {"captcha": "un captcha", "acces refuse": "un acces refuse par le site",
                 "connexion coupee": "une connexion qui coupe", "compte deconnecte": "un compte deconnecte"}
SEUIL_DANS_TOUR = 4     # 4 sorties d'outil sur le meme obstacle dans un tour : il boucle
TOURS_OBSTACLE = 2      # le meme obstacle 2 tours de suite : pause


def obstacles_du_tour(session_id: str, depuis: float) -> dict[str, int]:
    """Nombre de sorties d'outil du tour qui butent sur chaque obstacle."""
    compte: dict[str, int] = {}
    try:
        con = sqlite3.connect(f"file:{_home() / 'state.db'}?mode=ro", uri=True, timeout=5)
        try:
            rows = con.execute("select content from messages where session_id=? and role='tool' "
                               "and timestamp>=?", (session_id, depuis)).fetchall()
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return compte
    for (txt,) in rows:
        txt = (txt or "")[:20000]
        for nom, rx in OBSTACLES.items():
            if rx.search(txt):
                compte[nom] = compte.get(nom, 0) + 1
    return compte


def obstacle_principal(compte: dict[str, int]) -> tuple[str, int]:
    if not compte:
        return "", 0
    nom = max(compte, key=compte.get)
    return (nom, compte[nom]) if compte[nom] >= 2 else ("", 0)


def prevenir_vj(titre: str, texte: str) -> None:
    """Pastille du QG : USER voit l'alerte meme s'il ne regarde pas le topic."""
    qg = shutil.which("qg-attente") or "/usr/local/bin/qg-attente"
    try:
        subprocess.run([qg, "add", titre, "--resume", texte, "--source", "goal-preuve"],
                       timeout=20, capture_output=True, stdin=subprocess.DEVNULL)
    except Exception as exc:  # noqa: BLE001
        logger.warning("goal-preuve: alerte QG impossible (%s)", exc)


# ── Regle 3 : verificateur neuf ──────────────────────────────────────

PROMPT_VERIF = """Tu es un verificateur independant. Un agent affirme avoir termine l'objectif ci-dessous.
Tu n'as pas son historique. Tu peux seulement lire (Read, Grep, Glob, git diff/status/log/show, ls, cat).
Ta mission : chercher le faux travail. Verifie en lisant les fichiers :
- chaque case cochee de PROGRESS.md correspond a du travail reel ;
- pas de fonction vide, de TODO, de valeur codee en dur pour faire passer une preuve, de test saute ou supprime ;
- les commandes de preuve testent vraiment le resultat (pas une preuve qui passe toujours) ;
- le resultat repond a l'objectif, pas a une version reduite.
Sois concret et bref. Termine OBLIGATOIREMENT par une ligne seule :
VERDICT: OK
ou
VERDICT: KO - <raisons precises, ce qu'il reste a faire>

## Objectif
{goal}

## PROGRESS.md ({progress})
{progress_txt}

## Preuves relancees a l'instant
{preuves}

## Changements dans le Dossier ({dossier})
{diff}
"""


def _claude() -> str | None:
    return shutil.which("claude") or next(
        (str(p) for p in [Path.home() / ".local/bin/claude"] if p.exists()), None)


def verifier(goal: str, progress: Path, r: dict) -> tuple[str, str]:
    """('ok'|'ko'|'indispo', raison)."""
    dossier = _dossier_travail(progress) or progress.parent
    try:
        preuves = subprocess.run(["/usr/bin/python3", str(SCRIPT), str(progress), "--rapport"],
                                 capture_output=True, text=True, timeout=600, check=False).stdout[-6000:]
    except Exception as exc:  # noqa: BLE001
        preuves = f"(preuves non relancees : {exc})"
    diff = (_git(dossier, "status", "--short") + "\n" + _git(dossier, "diff", "HEAD", "--stat"))[-4000:].strip() \
        or "(pas un depot git ou aucun changement suivi)"
    try:
        progress_txt = progress.read_text(encoding="utf-8", errors="replace")[-6000:]
    except Exception:  # noqa: BLE001
        progress_txt = "(absent)"
    prompt = PROMPT_VERIF.format(goal=goal[:3000], progress=progress, progress_txt=progress_txt,
                                 preuves=preuves or "(aucune sortie)", dossier=dossier, diff=diff)
    cle = hashlib.sha256((goal + progress_txt + preuves + diff + empreinte(progress)).encode()).hexdigest()
    etat = _etat_plugin(progress.parent.name)
    cache = etat.get("cache_verif", {})
    if cle in cache:
        v, raison = cache[cle]
        return v, raison + " (meme etat que la verification precedente)"
    exe = _claude()
    if not exe:
        return "indispo", "claude introuvable"
    cmd = [exe, "-p", prompt, "--model", str(r["modele_verificateur"]), "--setting-sources", "",
           "--no-session-persistence",
           "--allowedTools", "Read,Grep,Glob,Bash(git diff:*),Bash(git status:*),Bash(git log:*),"
                             "Bash(git show:*),Bash(ls:*),Bash(cat:*),Bash(wc:*),Bash(head:*),Bash(tail:*)",
           "--disallowedTools", "Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent,Task"]
    try:
        p = subprocess.run(cmd, cwd=str(dossier), capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           timeout=int(r["delai_verificateur_s"]), check=False)
        sortie = (p.stdout or "").strip()
    except subprocess.TimeoutExpired:
        return "indispo", f"verificateur trop long (> {r['delai_verificateur_s']} s)"
    except Exception as exc:  # noqa: BLE001
        return "indispo", f"verificateur en erreur : {exc}"
    m = None
    for m in re.finditer(r"VERDICT\s*:\s*(OK|KO)\b\s*[-:]*\s*(.*)", sortie, re.I | re.S):
        pass
    if m is None:
        return "indispo", f"verificateur sans verdict : {sortie[-300:]}"
    v = "ok" if m.group(1).upper() == "OK" else "ko"
    raison = m.group(2).strip()[:1500] if v == "ko" else "travail confirme par le verificateur"
    if v == "ko":
        corps = sortie[: m.start()].strip()[-1500:]
        raison = (raison + ("\n\nDetail :\n" + corps if corps else "")).strip()
    cache[cle] = [v, raison]
    etat["cache_verif"] = dict(list(cache.items())[-10:])
    _sauver_etat_plugin(progress.parent.name, etat)
    return v, raison


PROMPT_KO = """[Le verificateur independant a refuse la fin du goal]
Objectif : {goal}

Ses raisons :
{raison}

Corrige ces points pour de vrai, rouvre dans {progress} les cases concernees (`- [ ]`), puis recoche-les une fois faites."""


# ── Enveloppes ───────────────────────────────────────────────────────

def _envelopper_set(goals_mod) -> None:
    gm = goals_mod.GoalManager
    origine = gm.set
    if getattr(origine, "_goal_preuve", False):
        return

    @functools.wraps(origine)
    def set_avec_preuve(self, goal, *a, **kw):
        state = origine(self, goal, *a, **kw)
        try:
            if est_libre(state.goal):
                _journal(f"{self.session_id} goal [libre] : regles 1-3 et 5 desactivees")
                return state
            progress = chemin_progress(self.session_id)
            progress.parent.mkdir(parents=True, exist_ok=True)
            self.add_gate(commande_gate(progress), timeout_seconds=900,
                          max_retries=max(int(state.max_turns or 20), 3))
            _sauver_etat_plugin(self.session_id, {"depuis": state.created_at, "empreinte": empreinte(progress),
                                                  "tours_identiques": 0})
            _kick_par_goal[state.goal] = str(progress)
            _journal(f"{self.session_id} goal pose, gate {progress}")
            return self._state
        except Exception as exc:  # noqa: BLE001
            logger.warning("goal-preuve: set non enveloppe (%s)", exc)
            return state

    set_avec_preuve._goal_preuve = True
    gm.set = set_avec_preuve


def _envelopper_kick(goals_mod) -> None:
    origine = getattr(goals_mod, "goal_kick_prompt", None)
    if origine is None or getattr(origine, "_goal_preuve", False):
        logger.info("goal-preuve: goal_kick_prompt absent, la note de depart passe par la gate seule")
        return

    @functools.wraps(origine)
    def kick(goal, *a, **kw):
        texte = origine(goal, *a, **kw)
        progress = _kick_par_goal.pop(goal, None)
        return texte + note_depart(Path(progress)) if progress else texte

    kick._goal_preuve = True
    goals_mod.goal_kick_prompt = kick


def _envelopper_juge(goals_mod) -> None:
    origine = getattr(goals_mod, "_call_goal_judge_llm", None)
    if origine is None or getattr(origine, "_goal_preuve", False):
        logger.warning("goal-preuve: _call_goal_judge_llm absent, regle 4 inactive")
        return

    @functools.wraps(origine)
    def juge(call_llm, system_prompt, user_prompt, timeout):
        if getattr(_local, "avec_gates", False):
            r = reglages()
            try:
                resp = call_llm(task="goal_judge", provider=r["fournisseur_juge"], model=r["modele_juge"],
                                messages=[{"role": "system", "content": system_prompt},
                                          {"role": "user", "content": user_prompt}],
                                temperature=0, max_tokens=goals_mod._goal_judge_max_tokens(), timeout=timeout)
                return resp.choices[0].message.content or ""
            except Exception as exc:  # noqa: BLE001
                logger.info("goal-preuve: juge %s en echec (%s), juge par defaut", r["modele_juge"], exc)
        return origine(call_llm, system_prompt, user_prompt, timeout)

    juge._goal_preuve = True
    goals_mod._call_goal_judge_llm = juge


def _envelopper_evaluate(goals_mod) -> None:
    gm = goals_mod.GoalManager
    origine = gm.evaluate_after_turn
    if getattr(origine, "_goal_preuve", False):
        return
    _decision = goals_mod._decision

    @functools.wraps(origine)
    def evaluate(self, last_response, *a, **kw):
        state = getattr(self, "_state", None)
        _local.avec_gates = bool(state is not None and getattr(state, "gates", None))
        try:
            decision = origine(self, last_response, *a, **kw)
        finally:
            _local.avec_gates = False
        try:
            finale = _apres(self, decision)
        except Exception as exc:  # noqa: BLE001
            logger.warning("goal-preuve: controle apres tour en echec (%s), decision d'origine", exc)
            finale = decision
        try:
            _noter_tour(self, finale)
        except Exception as exc:  # noqa: BLE001
            logger.warning("goal-preuve: historique du tour impossible (%s)", exc)
        return finale

    def _noter_tour(self, decision: dict) -> None:
        """Une ligne par tour dans etat.json : verdict, phrase du juge, cout, obstacle."""
        state = getattr(self, "_state", None)
        if state is None or not a_notre_gate(state) or decision.get("verdict") in ("inactive", "waiting"):
            return
        sid = self.session_id
        etat = _etat_plugin(sid)
        maintenant = time.time()
        avant = float(etat.get("dernier_t") or getattr(state, "created_at", 0) or 0)
        topic = _topic_de_session(sid)
        ob = getattr(_local, "obstacle", ("", 0))
        tours = etat.setdefault("tours", [])
        tours.append({
            "n": int(getattr(state, "turns_used", len(tours) + 1) or len(tours) + 1),
            "t": maintenant,
            "verdict": decision.get("verdict") or "",
            "raison": (getattr(state, "last_reason", "") or decision.get("reason") or "")[:400],
            "cout_usd": round(depense_topic(topic, avant), 3) if topic else 0.0,
            "obstacle": ob[0], "obstacle_n": ob[1]})
        del tours[:-60]
        etat["dernier_t"] = maintenant
        _sauver_etat_plugin(sid, etat)

    def _apres(self, decision: dict) -> dict:
        state = getattr(self, "_state", None)
        if state is None or not a_notre_gate(state) or decision.get("verdict") in ("inactive", "waiting"):
            return decision
        if decision.get("status") == "active" and self.is_waiting():
            return decision
        r = reglages()
        sid = self.session_id
        progress = chemin_progress(sid)

        # Obstacle du tour : captcha, acces refuse, connexion, compte deconnecte.
        etat0 = _etat_plugin(sid)
        depuis_tour = float(etat0.get("dernier_t") or getattr(state, "created_at", 0) or 0)
        ob = obstacle_principal(obstacles_du_tour(sid, depuis_tour))
        _local.obstacle = ob

        # Regle 3 : le juge dit done -> verificateur neuf.
        if decision.get("verdict") == "done":
            if not r["verificateur"]:
                return decision
            v, raison = verifier(state.goal, progress, r)
            _journal(f"{sid} verificateur : {v} {raison[:200]!r}")
            if v == "ok":
                decision["message"] = (decision.get("message") or "") + "\nVerificateur independant : OK."
                return decision
            if v == "indispo":
                decision["message"] = (decision.get("message") or "") + \
                    f"\nVerificateur independant indisponible ({raison[:200]}) : fin acceptee sur les preuves seules."
                return decision
            state.status = "active"
            state.last_verdict = "verifier_ko"
            state.last_reason = raison[:500]
            if state.turns_used >= state.max_turns:
                return self._budget_pause(state, "verifier_ko", raison[:300],
                                          note=" (le verificateur a refuse la fin)")
            self._save()
            prompt = PROMPT_KO.format(goal=state.goal, raison=raison, progress=progress)
            return _decision("active", True, prompt, "continue", f"verificateur KO : {raison[:300]}",
                             f"✗ Verificateur independant : KO ({state.turns_used}/{state.max_turns}). "
                             f"{raison[:300]}")

        if not decision.get("should_continue"):
            return decision

        # Obstacle : 4 bute dans un tour, ou le meme 2 tours de suite -> pause et alerte.
        if ob[0]:
            precedents = [t.get("obstacle") for t in (etat0.get("tours") or [])[-(TOURS_OBSTACLE - 1):]]
            de_suite = len(precedents) == TOURS_OBSTACLE - 1 and all(p == ob[0] for p in precedents)
            if ob[1] >= SEUIL_DANS_TOUR or de_suite:
                mot = MOTS_OBSTACLE.get(ob[0], ob[0])
                pourquoi = (f"{ob[1]} fois dans le meme tour" if ob[1] >= SEUIL_DANS_TOUR
                            else f"{TOURS_OBSTACLE} tours de suite")
                _journal(f"{sid} pause : obstacle {ob[0]} ({pourquoi})")
                texte = (f"Le goal bute sur {mot} ({pourquoi}). Il est en pause pour ne pas bruler des tours. "
                         f"Objectif : {state.goal[:200]}")
                prevenir_vj(f"Goal en pause : {mot}", texte)
                return self._pause_decision(
                    f"obstacle : {mot} ({pourquoi})", "obstacle", f"obstacle {ob[0]}",
                    f"⏸ Goal en pause : l'agent bute sur {mot} ({pourquoi}). "
                    "Regle l'obstacle, puis /goal resume.")

        # Regle 5a : tours sans aucun changement.
        etat = _etat_plugin(sid)
        emp = empreinte(progress)
        identiques = etat.get("tours_identiques", 0) + 1 if emp == etat.get("empreinte") else 0
        etat["empreinte"] = emp
        limite = int(r["tours_sans_changement"])
        if identiques >= limite:
            etat["tours_identiques"] = 0
            _sauver_etat_plugin(sid, etat)
            _journal(f"{sid} pause : {limite} tours sans changement")
            prevenir_vj("Goal en pause : il tourne en rond",
                        f"{limite} tours sans aucun changement. Objectif : {state.goal[:200]}")
            return self._pause_decision(
                f"{limite} tours sans aucun changement (PROGRESS.md et Dossier)", "stalled",
                f"{limite} tours sans changement",
                f"⏸ Goal en pause : {limite} tours sans aucun changement dans PROGRESS.md ni dans le Dossier. "
                "/goal resume pour relancer, /goal clear pour arreter.")
        etat["tours_identiques"] = identiques

        # Regle 5b : plafond de depense du topic depuis le debut du goal (ou la derniere pause budget).
        topic = _topic_de_session(sid)
        if topic:
            depuis = float(etat.get("depuis") or getattr(state, "created_at", 0) or 0)
            cout = depense_topic(topic, depuis)
            plafond = float(r["plafond_usd"])
            if cout >= plafond:
                etat["depuis"] = time.time()
                _sauver_etat_plugin(sid, etat)
                _journal(f"{sid} pause : depense {cout:.2f} $ >= {plafond:.0f} $")
                prevenir_vj("Goal en pause : plafond de depense",
                            f"{cout:.0f} $ depenses, plafond {plafond:.0f} $. Objectif : {state.goal[:200]}")
                return self._pause_decision(
                    f"plafond de depense atteint ({cout:.0f} $ equivalent API)", "budget",
                    f"depense {cout:.2f} $", f"⏸ Goal en pause : {cout:.0f} $ depenses (equivalent API) depuis "
                    f"le debut, plafond {plafond:.0f} $. /goal resume rouvre un plafond neuf.")
        _sauver_etat_plugin(sid, etat)
        return decision

    evaluate._goal_preuve = True
    gm.evaluate_after_turn = evaluate


def installer() -> bool:
    try:
        import hermes_cli.goals as goals_mod
    except Exception as exc:  # noqa: BLE001
        logger.warning("goal-preuve: hermes_cli.goals introuvable (%s), plugin inactif", exc)
        return False
    for f in (_envelopper_set, _envelopper_kick, _envelopper_juge, _envelopper_evaluate):
        try:
            f(goals_mod)
        except Exception as exc:  # noqa: BLE001
            logger.warning("goal-preuve: %s non pose (%s)", f.__name__, exc)
    return True


def register(ctx) -> None:  # noqa: ARG001
    if installer():
        logger.info("goal-preuve: 5 regles actives")
