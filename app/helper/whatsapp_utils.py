"""
app/helper/whatsapp_utils.py

Low-level WhatsApp send helpers and user DB lookup.
Pure utilities — no LLM calls, no session management.
"""

from app.core.logger import logger
from app.helper.constant import MSG
from app.helper.phone_utils import to_twilio_number
from app.helper.session import session_save
from app.repository.whatsapp_report_queries import WhatsAppReportQueries
from app.services.whatsapp_service import WhatsAppService


async def query_user_by_clean_phone(clean: str) -> dict | None:
    return await WhatsAppReportQueries.get_user_by_clean_phone(clean)


async def send_message(clean_phone: str, message: str) -> None:
    """Send a plain text message to *clean_phone*."""
    try:
        twilio_to = to_twilio_number(clean_phone)
        logger.info("send_message: sending to=%s", twilio_to)
        result = WhatsAppService().send_report(to_number=twilio_to, message=message)
        logger.info("send_message: success sid=%s", result.get("sid"))
    except Exception:
        logger.exception("send_message failed for %s", clean_phone)


async def send_welcome(clean_phone: str) -> None:
    """Send the main menu and save session step."""
    try:
        session_save(clean_phone, step="awaiting_menu_choice")
        twilio_to = to_twilio_number(clean_phone)
        logger.info("send_welcome: sending to=%s", twilio_to)
        result = WhatsAppService().send_report(to_number=twilio_to, message=MSG["welcome"])
        logger.info("send_welcome: success sid=%s", result.get("sid"))
    except Exception:
        logger.exception("send_welcome failed for %s", clean_phone)
