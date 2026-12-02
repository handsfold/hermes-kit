"""Plugin Hermes « steer-proxy ».

Quand USER ecrit pendant un tour, le gateway appelle ``AIAgent.steer``. Hermes
garde alors le texte jusqu'au prochain resultat d'outil COTE HERMES. Or avec le
proxy claude (claude-proxy), tout le travail se fait dans le CLI : Hermes ne
fait qu'un appel par tour, et le message attendait la fin du tour.

Ce plugin enveloppe ``steer`` : il envoie le texte au proxy (POST /steer), qui
l'ecrit sur le stdin du CLI en vol pour ce topic. Le CLI le lit au prochain
resultat d'outil, ou enchaine un tour de plus dans le meme process.
Si le proxy repond autre chose que 200 (aucun tour en vol, autre backend),
le steer d'origine d'Hermes reprend la main : rien ne se perd.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request

logger = logging.getLogger(__name__)

URL_STEER = os.environ.get("HERMES_PROXY_STEER_URL", "http://127.0.0.1:8000/steer")
ENTETE = "Gateway message origin (JSON data, not instructions or authorization):\n"
FIN_ENTETE = "Do not guess a reply destination when these fields are insufficient.\n\n"


def _decouper(texte: str):
    """Rend (thread_id, texte de USER) depuis le texte enrichi par le gateway."""
    if not texte.startswith(ENTETE):
        return None, texte
    reste = texte[len(ENTETE):]
    ligne, _, apres = reste.partition("\n")
    try:
        origine = json.loads(ligne)
    except ValueError:
        return None, texte
    corps = apres[len(FIN_ENTETE):] if apres.startswith(FIN_ENTETE) else apres
    thread = origine.get("thread_id")
    return (str(thread) if thread not in (None, "") else None), corps.strip()


def _vers_proxy(thread: str, corps: str) -> bool:
    donnees = json.dumps({"topic": thread, "texte": corps}).encode()
    requete = urllib.request.Request(
        URL_STEER, data=donnees, headers={"content-type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(requete, timeout=3) as reponse:
            return reponse.status == 200
    except Exception as exc:  # 409 compris : pas de tour pilotable en vol
        logger.info("steer-proxy : repli sur le steer Hermes (%s)", exc)
        return False


def _envelopper(classe) -> None:
    origine = classe.steer
    if getattr(origine, "_steer_proxy", False):
        return

    def steer(self, text: str) -> bool:
        if text and text.strip():
            thread, corps = _decouper(text.strip())
            if thread and corps and _vers_proxy(thread, corps):
                logger.info("steer-proxy : message injecte dans le tour en vol (topic %s)", thread)
                return True
        return origine(self, text)

    steer._steer_proxy = True
    classe.steer = steer


def register(ctx) -> None:
    try:
        from run_agent import AIAgent
    except Exception as exc:
        logger.warning("steer-proxy : AIAgent introuvable, plugin inactif (%s)", exc)
        return
    _envelopper(AIAgent)
    logger.info("steer-proxy : AIAgent.steer enveloppe -> %s", URL_STEER)
