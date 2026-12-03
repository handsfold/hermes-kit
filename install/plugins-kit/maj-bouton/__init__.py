"""Plugin Hermes « maj-bouton » : recoit les boutons hkmaj:ok|plus|auto de hk-maj-verif.py.

Le travail est dans ~/.hermes/scripts/hk-maj-verif.py. « Mettre a jour » et « Toujours
automatiquement » le lancent hors du gateway (la relance douce suit la mise a jour).
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)
HERMES = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
SCRIPT = HERMES / "scripts" / "hk-maj-verif.py"


async def _script(*args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        str(SCRIPT),
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    sortie, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    return sortie.decode(errors="replace").strip()


async def _toucher(adapter, update, context) -> None:
    q = update.callback_query
    msg, u = q.message, q.from_user
    try:
        ok = adapter._is_callback_user_authorized(
            str(getattr(u, "id", "")),
            chat_id=str(msg.chat.id),
            chat_type=str(getattr(msg.chat, "type", "")),
            thread_id=str(getattr(msg, "message_thread_id", "") or ""),
            user_name=getattr(u, "full_name", None),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("[maj-bouton] controle d'acces : %s", e)
        ok = False
    if not ok:
        await q.answer(text="Non autorisé.")
        return
    choix = (q.data or "").split(":", 1)[-1]
    if choix not in ("ok", "plus", "auto"):
        return
    if choix == "auto":
        await _script("auto", "on")
    if choix in ("ok", "auto"):
        await _script("lancer")
    texte = await _script("msg", choix)
    await q.answer(text=texte[:190])
    try:
        await q.edit_message_text(text=f"{(msg.text or '').rstrip()}\n\n{texte}", reply_markup=None)
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.warning("[maj-bouton] edition : %s", e)


def register(ctx) -> None:
    def fabrique(app, adapter):
        from telegram.ext import CallbackQueryHandler

        if app is not None:

            async def cb(update, context):
                try:
                    await _toucher(adapter, update, context)
                except Exception as e:  # noqa: BLE001
                    logger.error("[maj-bouton] toucher : %s", e, exc_info=True)

            app.add_handler(CallbackQueryHandler(cb, pattern=r"^hkmaj:"))

    ctx.register_telegram_handler(fabrique)
