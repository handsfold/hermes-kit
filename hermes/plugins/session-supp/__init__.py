"""Plugin Hermes « session-supp ».

Ajoute la commande /supp pour supprimer une session depuis Telegram sans avoir
a copier un ID. Le bot est mono-utilisateur (un seul TELEGRAM_ALLOWED_USERS),
donc on liste toutes les sessions Telegram, numerotees, et on supprime par numero.

Usage :
    /supp            liste les 10 dernieres sessions, numerotees
    /supp 3          montre la n°3 et demande confirmation
    /supp 3 ok       supprime la n°3

Etat : state.db (lecture directe pour lister) ; suppression via le CLI canonique
`hermes sessions delete <id> --yes` (reutilise la logique testee, nettoie toutes
les tables + l'index FTS).
"""

from __future__ import annotations

import logging
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Mapping numero -> id, rempli au dernier /supp. Le bot est mono-utilisateur,
# donc un seul mapping global suffit (pas de scoping par session).
_dernier_listing: List[Dict[str, str]] = []

DELAI_SUPPRESSION_S = 60
NB_LISTE = 10


def _hermes_home() -> Path:
    val = (os.environ.get("HERMES_HOME") or "").strip()
    return Path(val).resolve() if val else (Path.home() / ".hermes").resolve()


def _fichier_state() -> Path:
    return _hermes_home() / "state.db"


def _age(ts: Optional[float]) -> str:
    """Age lisible : 'a l'instant', '8 min', '3 h', '2 j'."""
    if not ts:
        return "?"
    delta = max(0, int(time.time() - ts))
    if delta < 90:
        return "à l'instant"
    if delta < 3600:
        return f"{delta // 60} min"
    if delta < 86400:
        return f"{delta // 3600} h"
    return f"{delta // 86400} j"


def _lister_sessions(nombre: int = NB_LISTE) -> List[Dict[str, Any]]:
    """Lit state.db en lecture seule : les N sessions Telegram les plus recentes."""
    chemin = _fichier_state()
    if not chemin.exists():
        return []
    # Ordre : derniere activite, sinon dernier message. Les sessions archivees
    # sont exclues (elles sont deja cachees pour l'utilisateur).
    requete = """
        SELECT s.id,
               COALESCE(NULLIF(s.title, ''), '(sans titre)') AS titre,
               COALESCE(s.last_activity_at,
                        (SELECT MAX(timestamp) FROM messages m WHERE m.session_id = s.id),
                        0) AS quand
        FROM sessions s
        WHERE s.source = 'telegram' AND COALESCE(s.archived, 0) = 0
        ORDER BY quand DESC
        LIMIT ?
    """
    try:
        con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True, timeout=5)
        try:
            lignes = con.execute(requete, (nombre,)).fetchall()
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001
        logger.warning("session-supp : lecture state.db impossible : %s", exc)
        return []
    return [{"id": r[0], "titre": r[1], "quand": r[2]} for r in lignes]


def _session_existe(session_id: str) -> bool:
    chemin = _fichier_state()
    if not chemin.exists():
        return False
    try:
        con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute(
                "SELECT 1 FROM sessions WHERE id = ? LIMIT 1", (session_id,)
            ).fetchone()
        finally:
            con.close()
        return row is not None
    except Exception:  # noqa: BLE001
        return False


def _supprimer(session_id: str) -> Dict[str, Any]:
    """Supprime via le CLI canonique. sys.executable = le python d'Hermes.

    Le CLI renvoie code 0 meme sur « not found », donc on ne se fie pas au code
    retour : on verifie que la ligne a bien disparu de state.db.
    """
    env = dict(os.environ)
    env.setdefault("HERMES_HOME", str(_hermes_home()))
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "hermes_cli.main",
             "sessions", "delete", session_id, "--yes"],
            capture_output=True, text=True,
            timeout=DELAI_SUPPRESSION_S, env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "erreur": f"delai depasse ({DELAI_SUPPRESSION_S} s)"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "erreur": f"{type(exc).__name__}: {exc}"}

    if _session_existe(session_id):
        detail = (proc.stderr or proc.stdout or "").strip()[-300:]
        return {"ok": False, "erreur": detail or "la session est toujours présente"}
    return {"ok": True}


def _formater_liste(sessions: List[Dict[str, Any]]) -> str:
    if not sessions:
        return "Aucune session Telegram à supprimer."
    lignes = ["Tes sessions (la plus récente en haut) :", ""]
    for i, s in enumerate(sessions, start=1):
        titre = str(s["titre"])[:48]
        lignes.append(f"{i}. {titre}  ·  {_age(s['quand'])}")
    lignes.append("")
    lignes.append("Pour supprimer : /supp <numéro>  (puis confirme).")
    return "\n".join(lignes)


def _commande_supp(raw_args: str) -> str:
    global _dernier_listing
    args = (raw_args or "").strip().split()

    # /supp seul -> lister et memoriser le mapping numero -> id.
    if not args:
        sessions = _lister_sessions()
        _dernier_listing = [{"id": s["id"], "titre": str(s["titre"])} for s in sessions]
        return _formater_liste(sessions)

    # Le 1er argument doit etre un numero.
    if not args[0].isdigit():
        return ("Usage :\n"
                "/supp            liste tes sessions\n"
                "/supp 3          prépare la suppression de la n°3\n"
                "/supp 3 ok       confirme et supprime")

    numero = int(args[0])
    confirme = len(args) > 1 and args[1].lower() in ("ok", "oui", "confirme", "confirmer")

    if not _dernier_listing:
        return "Fais d'abord /supp pour afficher la liste, puis /supp <numéro>."
    if numero < 1 or numero > len(_dernier_listing):
        return f"Numéro hors liste. Choisis entre 1 et {len(_dernier_listing)}. Refais /supp au besoin."

    cible = _dernier_listing[numero - 1]
    titre = cible["titre"][:60]

    # Etape 1 : demander confirmation.
    if not confirme:
        return (f"Supprimer la session n°{numero} ?\n"
                f"« {titre} »\n\n"
                f"Confirme avec : /supp {numero} ok")

    # Etape 2 : supprimer.
    res = _supprimer(cible["id"])
    if not res.get("ok"):
        return f"Échec de la suppression : {res.get('erreur')}"
    # Retirer l'entree du mapping pour que les numeros restants ne glissent pas
    # vers une mauvaise cible avant le prochain /supp.
    _dernier_listing.pop(numero - 1)
    return f"Session n°{numero} supprimée : « {titre} ».\nRefais /supp pour une liste à jour."


def register(ctx) -> None:
    ctx.register_command(
        name="supp",
        handler=_commande_supp,
        description="Supprimer une session par son numéro (sans ID)",
        args_hint="[numéro] [ok]",
    )
    logger.info("session-supp : commande /supp enregistree")
