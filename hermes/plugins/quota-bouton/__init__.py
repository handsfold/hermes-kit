"""Plugin Hermes « quota-bouton » (2026-10-25).

Recoit les boutons de l'alerte quota postee par quota-veilleur.py :
- quota:s:medium / quota:s:high : passe tous les topics Opus sur Sonnet 5.5
  avec l'effort choisi (quota-veilleur.py sonnet <effort>) ;
- quota:o : reste sur Opus, rien ne change.

Annonce de la nouvelle semaine (2026-10-26) : quota:m:<o|s> choisit le modele,
puis quota:t:<o|s>:<effort> l'applique avec l'effort a TOUS les topics Claude
(quota-veilleur.py tout <o|s> <effort>).

Sans toucher, rien ne bouge. Le retour sur Opus au nouveau jour est fait par
le veilleur lui-meme (fonction rythme), qui l'annonce dans le QG.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path

logger = logging.getLogger(__name__)

SCRIPT = Path.home() / ".hermes/scripts/quota-veilleur.py"


async def _lancer(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        "/usr/bin/python3", str(SCRIPT), *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "HOME": str(Path.home())})
    sortie, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
    return proc.returncode, sortie.decode(errors="replace")


async def _retirer_boutons(q, texte: str) -> None:
    base = (q.message.text or "").rstrip()
    try:
        await q.edit_message_text(text=f"{base}\n\n{texte}", reply_markup=None)
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.warning("[quota-bouton] edition : %s", e)


MODELES = {"o": "Opus 5.5", "s": "Sonnet 5.5"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def _clavier(lignes):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([[InlineKeyboardButton(t, callback_data=d) for t, d in l] for l in lignes])


def _clavier_modeles():
    return _clavier([[(n, f"quota:m:{c}") for c, n in MODELES.items()],
                     [("Garder ainsi", "quota:garder")]])


def _clavier_efforts(c):
    return _clavier([[(e, f"quota:t:{c}:{e}") for e in EFFORTS[:3]],
                     [(e, f"quota:t:{c}:{e}") for e in EFFORTS[3:]] + [("Retour", "quota:retour")]])


async def _changer_clavier(q, clavier) -> None:
    try:
        await q.edit_message_reply_markup(reply_markup=clavier)
    except Exception as e:  # noqa: BLE001
        if "not modified" not in str(e).lower():
            logger.warning("[quota-bouton] clavier : %s", e)


async def _toucher(adapter, update, context) -> None:
    q = update.callback_query
    msg = q.message
    u = q.from_user
    uid = str(getattr(u, "id", ""))
    try:
        ok = adapter._is_callback_user_authorized(
            uid, chat_id=str(msg.chat.id), chat_type=str(getattr(msg.chat, "type", "")),
            thread_id=str(getattr(msg, "message_thread_id", "") or ""),
            user_name=getattr(u, "full_name", None))
    except Exception as e:  # noqa: BLE001
        logger.warning("[quota-bouton] controle d'acces : %s", e)
        ok = False
    if not ok:
        await q.answer(text="Non autorisé."); return
    data = q.data or ""
    if data == "quota:o":
        await q.answer(text="Reste sur Opus.")
        await _retirer_boutons(q, "Choix : rester sur Opus. Rien n'a changé.")
        return
    # Annonce de la nouvelle semaine (2026-10-26) : tout repasser sur Opus, ou garder.
    if data == "quota:garder":
        await q.answer(text="Rien ne change.")
        await _retirer_boutons(q, "Choix : garder ainsi. Rien n'a changé.")
        return
    m = re.fullmatch(r"quota:m:([os])", data)
    if m:
        await q.answer(text=f"{MODELES[m.group(1)]} : choisis l'effort.")
        await _changer_clavier(q, _clavier_efforts(m.group(1)))
        return
    if data == "quota:retour":
        await q.answer()
        await _changer_clavier(q, _clavier_modeles())
        return
    m = re.fullmatch(r"quota:t:([os]):(low|medium|high|xhigh|max)", data)
    if m:
        c, effort = m.groups()
        await q.answer(text=f"{MODELES[c]} · {effort}…")
        try:
            code, sortie = await _lancer("tout", c, effort)
        except Exception as e:  # noqa: BLE001
            logger.error("[quota-bouton] tout : %s", e, exc_info=True)
            await _retirer_boutons(q, f"Échec du changement : {e}")
            return
        n = re.search(r"topics changés\s*:\s*(\d+)", sortie)
        if code != 0 or not n:
            logger.error("[quota-bouton] sortie : %s", sortie[-300:])
            await _retirer_boutons(q, f"Échec du changement (code {code}). Rien n'a bougé.")
            return
        await _retirer_boutons(q, f"Fait : tous les topics sur {MODELES[c]} · effort {effort} "
                                  f"({n.group(1)} topics changés). Actif après le redémarrage "
                                  "d'Hermès, à la fin des tours en cours.")
        return
    if data == "quota:opus-tout":
        await q.answer(text="Retour sur Opus 5.5…")
        try:
            code, sortie = await _lancer("opus-tout")
        except Exception as e:  # noqa: BLE001
            logger.error("[quota-bouton] opus-tout : %s", e, exc_info=True)
            await _retirer_boutons(q, f"Échec du retour sur Opus : {e}")
            return
        n = re.search(r"topics changés\s*:\s*(\d+)", sortie)
        if code != 0 or not n:
            logger.error("[quota-bouton] sortie : %s", sortie[-300:])
            await _retirer_boutons(q, f"Échec du retour sur Opus (code {code}).")
            return
        await _retirer_boutons(q, f"Fait : {n.group(1)} topics repassés sur Opus 5.5. "
                                  "Actif après le redémarrage d'Hermès, à la fin des tours en cours.")
        return
    m = re.fullmatch(r"quota:s:(medium|high)", data)
    if not m:
        await q.answer(text="Action inconnue."); return
    effort = m.group(1)
    await q.answer(text=f"Bascule sur Sonnet 5.5 · {effort}…")
    try:
        code, sortie = await _lancer("sonnet", effort)
    except Exception as e:  # noqa: BLE001
        logger.error("[quota-bouton] lancement : %s", e, exc_info=True)
        await _retirer_boutons(q, f"Échec de la bascule : {e}")
        return
    if code != 0:
        await _retirer_boutons(q, f"Échec de la bascule (code {code}). Tout reste sur Opus.")
        logger.error("[quota-bouton] sortie : %s", sortie[-300:])
        return
    n = re.search(r"topics changés\s*:\s*(\d+)", sortie)
    n = n.group(1) if n else "?"
    await _retirer_boutons(
        q, f"Fait : Sonnet 5.5, effort {effort}. {n} topics changés. Retour sur Opus au nouveau jour (minuit).")


def register(ctx) -> None:
    def fabrique(app, adapter):
        from telegram.ext import CallbackQueryHandler
        if app is not None:
            async def cb(update, context):
                try:
                    await _toucher(adapter, update, context)
                except Exception as e:  # noqa: BLE001
                    logger.error("[quota-bouton] toucher : %s", e, exc_info=True)
            app.add_handler(CallbackQueryHandler(cb, pattern=r"^quota:"))
    ctx.register_telegram_handler(fabrique)
