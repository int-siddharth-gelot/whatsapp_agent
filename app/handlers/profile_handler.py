"""
app/handlers/profile_handler.py

User profile / account WhatsApp message flow handlers.
"""

from app.core.logger import logger
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.helper.whatsapp_utils import send_message
from app.repository.whatsapp_report_queries import WhatsAppReportQueries


async def handle_user_profile_query(clean_phone: str) -> None:
    try:
        profile = await WhatsAppReportQueries.get_user_profile(clean_phone)
        if not profile:
            msg = await human_reply(HumanSituation.ERROR_FALLBACK)
            await send_message(clean_phone, msg)
            return

        plants = await WhatsAppReportQueries.get_user_plants_summary(profile)

        total_plants      = len(plants)
        active_plants     = [p for p in plants if p.get("is_active")]
        total_capacity_dc = sum(float(p.get("dc_capacity_kw") or 0) for p in plants)
        total_capacity_ac = sum(float(p.get("ac_capacity_kw") or 0) for p in plants)

        plant_lines = []
        for i, p in enumerate(plants, 1):
            location = ", ".join(filter(None, [p.get("city"), p.get("state")]))
            status   = "✅" if p.get("is_active") else "❌"
            plant_lines.append(
                f"  {status} *{i}. {p.get('plant_name') or 'Unnamed'}*\n"
                f"      📍 {location or 'N/A'}\n"
                f"      ⚡ DC: {float(p.get('dc_capacity_kw') or 0):.1f} kW  "
                f"| AC: {float(p.get('ac_capacity_kw') or 0):.1f} kW"
            )

        plant_block = "\n".join(plant_lines) if plant_lines else "  No plants linked."

        msg = (
            f"👤 *MY ACCOUNT*\n"
            f"{'━' * 26}\n"
            f"*Name*   : {profile.get('full_name') or 'N/A'}\n"
            f"*Email*  : {profile.get('email') or 'N/A'}\n"
            f"*Mobile* : +91{clean_phone}\n"
            f"*Role*   : {(profile.get('role') or 'N/A').title()}\n"
            f"\n"
            f"🏢 *ORGANISATION*\n"
            f"{'━' * 26}\n"
            f"*Name*    : {profile.get('tenant_name') or 'N/A'}\n"
            f"*City*    : {profile.get('tenant_city') or 'N/A'}\n"
            f"*State*   : {profile.get('tenant_state') or 'N/A'}\n"
            f"*Contact* : {profile.get('tenant_contact_person') or 'N/A'}\n"
            f"\n"
            f"🏭 *MY PLANTS ({total_plants} total, {len(active_plants)} active)*\n"
            f"{'━' * 26}\n"
            f"{plant_block}\n"
            f"\n"
            f"{'━' * 26}\n"
            f"⚡ *Total Capacity*\n"
            f"  DC: {total_capacity_dc:.1f} kW  |  AC: {total_capacity_ac:.1f} kW\n"
            f"\n"
            f"🌱 _Powered by IntelliSolar_"
        )

        await send_message(clean_phone, msg)

    except Exception:
        logger.exception("handle_user_profile_query failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)
