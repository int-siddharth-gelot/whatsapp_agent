"""
app/handlers/support_handler.py

Support menu WhatsApp message flow handlers.
"""

from app.core.logger import logger
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.helper.constant import MSG
from app.helper.session import session_clear, session_save
from app.helper.whatsapp_utils import send_message


async def send_support_menu(clean_phone: str) -> None:
    try:
        session_save(clean_phone, step="awaiting_support_choice")
        await send_message(clean_phone, MSG["support"])
    except Exception:
        logger.exception("send_support_menu failed for %s", clean_phone)


async def handle_support_choice(clean_phone: str, choice: int) -> None:
    try:
        messages = {
            1: MSG["support_email"],
            2: MSG["support_callback"],
            3: MSG["support_escalation"],
        }
        msg = messages.get(choice)
        if not msg:
            reply = await human_reply(HumanSituation.INVALID_CHOICE)
            await send_message(clean_phone, reply)
            return

        session_clear(clean_phone)
        await send_message(clean_phone, msg)

    except Exception:
        logger.exception("handle_support_choice failed for %s", clean_phone)
        reply = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, reply)
