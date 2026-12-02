"""Plugin Telegram: notifier quand le modèle/provider change (fallback).

Envoie un message visible dans le chat (pas un status bubble qui s'écrase).
"""
import logging

logger = logging.getLogger(__name__)

async def on_fallback_activated(agent, old_model, old_provider, new_model, new_provider, reason):
    """Appelé quand un fallback réussit - envoie un message Telegram."""
    try:
        from telegram import Update
        from telegram.ext import ContextTypes
        
        # Récupérer le bot et le chat_id depuis l'agent si dispo
        platform = getattr(agent, 'platform', None)
        if platform != 'telegram':
            return
            
        # Le chat_id est dans le contexte du gateway
        chat_id = getattr(agent, '_notification_chat_id', None)
        if not chat_id:
            return
            
        bot = getattr(agent, '_notification_bot', None)
        if not bot:
            return
        
        msg = (
            f"🔄 <b>Changement de modèle</b>\n"
            f"⛔ <code>{old_model}</code> via <code>{old_provider}</code> indisponible\n"
            f"✅ Nouveau : <code>{new_model}</code> via <code>{new_provider}</code>"
        )
        
        await bot.send_message(chat_id=chat_id, text=msg, parse_mode='HTML')
        logger.info(f"Fallback notice sent to Telegram: {old_model}->{new_model}")
        
    except Exception as e:
        logger.debug(f"Could not send fallback notice: {e}")

def patch_agent_fallback_notice():
    """Monkey-patch _buffer_fallback_notice pour ajouter l'envoi Telegram."""
    from agent.chat_completion_helpers import _buffer_fallback_notice as original
    
    async def patched_buffer_fallback_notice(agent, notice: str):
        # Appeler l'original
        original(agent, notice)
        
        # Essayer d'extraire les infos du notice pour envoyer en Telegram
        # Format: "⚠️ Model fallback: {old_model} via {old_provider} unavailable ({reason}); using {fb_model} via {fb_provider}."
        import re
        match = re.search(
            r'Model fallback:\s+(.+?)\s+via\s+(.+?)\s+unavailable\s+\(([^)]+)\);\s+using\s+(.+?)\s+via\s+(.+?)\.',
            notice
        )
        if match:
            old_model, old_provider, reason, new_model, new_provider = match.groups()
            # Programmer l'envoi async (non bloquant)
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                loop.create_task(on_fallback_activated(
                    agent, old_model, old_provider, new_model, new_provider, reason
                ))
            except RuntimeError:
                pass  # pas de loop
    
    import agent.chat_completion_helpers as mod
    mod._buffer_fallback_notice = patched_buffer_fallback_notice