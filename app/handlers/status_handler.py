"""
app/handlers/status_handler.py

Plant status WhatsApp message flow handlers.
"""

from app.core.logger import logger
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.helper.whatsapp_utils import query_user_by_clean_phone, send_message
from app.repository.whatsapp_report_queries import WhatsAppReportQueries
from app.services.report_builder import ReportBuilder


async def handle_status_query(clean_phone: str) -> None:
    try:
        user = await query_user_by_clean_phone(clean_phone)
        if not user or not user.get("is_active"):
            msg = await human_reply(HumanSituation.ERROR_FALLBACK)
            await send_message(clean_phone, msg)

        plants = await WhatsAppReportQueries.get_user_report_plants(user)

        if not plants:
            msg = await human_reply(HumanSituation.NO_PLANTS)
            await send_message(clean_phone, msg)
            return
        
        builder = ReportBuilder()

        if len(plants) == 1:
            result = await builder.build_plant_status_message(plants[0]["id"])
        else:
            plant_ids = [p["id"] for p in plants]
            result = await builder.build_plant_status_summary(plant_ids)

        await send_message(clean_phone, result["message"])
    
    except Exception:
        logger.exception("handle_plant_status_query failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)
