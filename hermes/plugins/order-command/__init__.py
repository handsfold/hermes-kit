"""Plugin Telegram: commande /order pour changer l'ordre des providers.

Usage dans Telegram:
    /order freellmapi routeur [prive] routeur-duel
    /order  (sans argument -> affiche l'ordre actuel)

Le plugin ecrit dans ~/.hermes/config.yaml, section model_catalog.ordre.
"""
import logging
import os
from typing import List

logger = logging.getLogger(__name__)

CONFIG = os.path.expanduser("~/.hermes/config.yaml")

VALID_PROVIDERS = {"freellmapi", "routeur", "[prive]", "routeur-duel", "openai-codex", "[prive]", "openrouter"}

def get_current_order() -> List[str]:
    with open(CONFIG, "r") as f:
        lines = f.readlines()
    
    order = []
    in_order = False
    for line in lines:
        if "ordre:" in line:
            in_order = True
            continue
        if in_order:
            if line.strip().startswith("- "):
                provider = line.strip()[2:].strip()
                order.append(provider)
            elif line.strip() and not line.startswith(" "):
                break
    return order

def set_order(providers: List[str]) -> str:
    with open(CONFIG, "r") as f:
        lines = f.readlines()
    
    out = []
    found = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if "ordre:" in line and not found:
            out.append(line)
            found = True
            i += 1
            while i < len(lines) and (lines[i].startswith(" ") or lines[i].startswith("\t")):
                i += 1
            for p in providers:
                out.append(f"    - {p}\n")
            continue
        out.append(line)
        i += 1
    
    if not found:
        return "Erreur: section ordre non trouvee"
    
    with open(CONFIG, "w") as f:
        f.writelines(out)
    
    return "Ordre mis a jour: " + " -> ".join(providers)

async def handle_order_command(update, context):
    from telegram import Update
    from telegram.ext import ContextTypes
    
    args = context.args or []
    
    if not args:
        order = get_current_order()
        msg = "Ordre actuel des providers:\n" + "\n".join(f"{i+1}. {p}" for i, p in enumerate(order))
        await update.message.reply_text(msg)
        return
    
    for p in args:
        if p not in VALID_PROVIDERS:
            await update.message.reply_text(f"Provider inconnu: {p}\nValides: {', '.join(VALID_PROVIDERS)}")
            return
    
    result = set_order(args)
    await update.message.reply_text(result)

def register_handlers(dispatcher):
    from telegram.ext import CommandHandler
    dispatcher.add_handler(CommandHandler("order", handle_order_command))
