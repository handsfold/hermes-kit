"""Plugin Hermes « relance-bouton » (USER, 27/11/2026).

Toute relance du gateway (systemctl reload, SIGUSR1, /restart, mise a jour) passe par ces boutons :
- demande : message au QG, boutons « Relancer » / « Non ». Sans clic, rien ne se relance.
- attente : apres « Relancer », le gateway attend la fin des tours ; bouton « Annuler ».
- abandon : si les tours ne finissent pas a temps, la relance est abandonnee, rien n'est coupe.
Le coeur est dans gateway/run_shutdown.py (RELANCE_HOOK, RELANCE_ETAT).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)
HERMES = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def _env(cle: str) -> str:
    try:
        for ligne in (HERMES / ".env").read_text(encoding="utf-8").splitlines():
            if ligne.startswith(cle + "="):
                return ligne.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return os.environ.get(cle, "")


def _clavier(*boutons):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in boutons]]}


def texte_et_clavier(evenement: str, actifs: int = 0):
    tours = f"{actifs} tour{'s' if actifs > 1 else ''} en cours"
    if evenement == "demande":
        return (f"Relance du gateway demandée ({tours}). Elle ne se fera que si tu appuies sur « Relancer ».",
                _clavier(("Relancer", "relance:ok"), ("Non", "relance:non")))
    if evenement == "attente":
        return (f"Relance acceptée. J'attends la fin des tours ({tours}), sans rien couper.",
                _clavier(("Annuler", "relance:annuler")))
    if evenement == "annulee":
        return ("Relance annulée. Rien n'a été coupé, le gateway continue.", None)
    if evenement == "abandon":
        return (f"Relance abandonnée : {tours} après l'attente maximale. Rien n'a été coupé.",
                _clavier(("Réessayer", "relance:ok")))
    return (f"Relance : {evenement}.", None)


def _envoyer(texte: str, clavier) -> None:
    jeton, chat = _env("TELEGRAM_BOT_TOKEN"), _env("TELEGRAM_HOME_CHANNEL")
    if not jeton or not chat:
        logger.warning("[relance-bouton] jeton ou QG absent : message non envoye")
        return
    data = {"chat_id": chat, "text": texte}
    fil = _env("TELEGRAM_HOME_CHANNEL_THREAD_ID")
    if fil and fil not in ("0", "None"):
        data["message_thread_id"] = fil
    if clavier:
        data["reply_markup"] = json.dumps(clavier)
    req = urllib.request.Request(f"https://api.telegram.org/bot{jeton}/sendMessage",
                                 data=urllib.parse.urlencode(data).encode())
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:  # noqa: BLE001
        logger.warning("[relance-bouton] envoi : %s", e)


def signal_relance(evenement: str, **info) -> None:
    texte, clavier = texte_et_clavier(evenement, int(info.get("actifs") or 0))
    threading.Thread(target=_envoyer, args=(texte, clavier), daemon=True).start()


async def _retirer_boutons(q, texte: str) -> None:
    base = (q.message.text or "").rstrip()
    try:
        await q.edit_message_text(text=f"{base}\n\n{texte}", reply_markup=None)
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.warning("[relance-bouton] edition : %s", e)


async def _toucher(adapter, update, context) -> None:
    from gateway import run_shutdown as rs
    q = update.callback_query
    msg, u = q.message, q.from_user
    try:
        ok = adapter._is_callback_user_authorized(
            str(getattr(u, "id", "")), chat_id=str(msg.chat.id), chat_type=str(getattr(msg.chat, "type", "")),
            thread_id=str(getattr(msg, "message_thread_id", "") or ""), user_name=getattr(u, "full_name", None))
    except Exception as e:  # noqa: BLE001
        logger.warning("[relance-bouton] controle d'acces : %s", e)
        ok = False
    if not ok:
        await q.answer(text="Non autorisé.")
        return
    data = q.data or ""
    if data == "relance:ok":
        rs.RELANCE_ETAT["accord"] = time.time()
        await q.answer(text="Relance lancée.")
        await _retirer_boutons(q, "Choix : relancer.")
        os.kill(os.getpid(), signal.SIGUSR1)
    elif data == "relance:non":
        rs.RELANCE_ETAT["demande"] = 0.0
        await q.answer(text="Pas de relance.")
        await _retirer_boutons(q, "Choix : pas de relance. Rien n'a bougé.")
    elif data == "relance:annuler":
        rs.RELANCE_ETAT["annuler"] = True
        await q.answer(text="Annulation demandée.")
        await _retirer_boutons(q, "Choix : annuler. Le gateway reprend sans couper.")


def register(ctx) -> None:
    from gateway import run_shutdown as rs
    rs.RELANCE_HOOK = signal_relance

    def fabrique(app, adapter):
        from telegram.ext import CallbackQueryHandler
        if app is not None:
            async def cb(update, context):
                try:
                    await _toucher(adapter, update, context)
                except Exception as e:  # noqa: BLE001
                    logger.error("[relance-bouton] toucher : %s", e, exc_info=True)
            app.add_handler(CallbackQueryHandler(cb, pattern=r"^relance:"))
    ctx.register_telegram_handler(fabrique)
