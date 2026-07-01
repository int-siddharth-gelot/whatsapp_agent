"""
app/handlers/report_handler.py

Report menu/plant/type/custom-date flow + report builders.
"""

from datetime import date, timedelta
from uuid import UUID

from app.core.logger import logger
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.agents.report_date_agent import extract_custom_report_request
from app.helper.constant import MSG
from app.helper.date_utils import _parse_date, _parse_date_range
from app.helper.phone_utils import to_twilio_number
from app.helper.session import session_clear, session_get, session_save
from app.helper.whatsapp_utils import query_user_by_clean_phone
from app.repository.whatsapp_report_queries import WhatsAppReportQueries
from app.services.report_builder import ReportBuilder
from app.services.whatsapp_service import WhatsAppService


# ─────────────────────────────────────────────────────────────
# Core report builders
# ─────────────────────────────────────────────────────────────

def _kwh_summary(report: dict) -> str:
    summary = report.get("summary") or {}
    kwh = (
        report.get("total_kwh")
        or report.get("total_generation")
        or summary.get("total_generation")
        or summary.get("today_generation_kwh")
    )
    if kwh is None:
        return ""

    lines = []
    try:
        lines.append(f"⚡ Generation: *{float(kwh):.1f} kWh*")
    except (ValueError, TypeError):
        return ""

    metric_labels = (
        ("pr", "PR", "%"),
        ("avg_pr", "Avg PR", "%"),
        ("ac_pr", "AC PR", "%"),
        ("avg_ac_pr", "Avg AC PR", "%"),
        ("dc_pr", "DC PR", "%"),
        ("avg_dc_pr", "Avg DC PR", "%"),
        ("ac_cuf", "AC CUF", "%"),
        ("avg_cuf", "Avg AC CUF", "%"),
        ("dc_cuf", "DC CUF", "%"),
        ("energy_yield", "Yield", " kWh/kW"),
        ("avg_energy_yield", "Avg Yield", " kWh/kW"),
    )
    for key, label, unit in metric_labels:
        value = summary.get(key)
        if value in (None, ""):
            continue
        try:
            suffix = unit if unit.startswith(" ") else f" {unit}"
            lines.append(f"{label}: *{float(value):.2f}{suffix}*")
        except (ValueError, TypeError):
            continue

    return "\n".join(lines) + "\n"


async def process_and_send_report(
    plant_id: UUID,
    to_number: str,
    report_date: date,
    tenant_id: UUID | None = None,
) -> None:
    logger.info(
        "Generating report: plant=%s tenant=%s date=%s to=%s",
        plant_id, tenant_id, report_date, to_number,
    )
    builder = ReportBuilder()
    report  = await builder.build_daily_report(
        plant_id=plant_id,
        report_date=report_date,
        generate_pdf=True,
        show_hierarchy=False,
    )
    whatsapp = WhatsAppService()

    if report.get("pdf_url"):
        whatsapp.send_report(
            to_number=to_number,
            message=(
                f"☀️ *Solar Report* — {report_date.strftime('%d-%m-%Y')}\n"
                "📄 Your PDF report is attached below."
            ),
            report_url=report["pdf_url"],
        )
    else:
        whatsapp.send_report(to_number=to_number, message=report["message"])

    logger.info(
        "Report sent: plant=%s date=%s pdf=%s",
        plant_id, report_date, report.get("pdf_url"),
    )


async def process_and_send_range_report(
    plant_id: UUID,
    to_number: str,
    start_date: date,
    end_date: date,
    tenant_id: UUID | None = None,
) -> None:
    logger.info(
        "Generating range report: plant=%s %s → %s to=%s",
        plant_id, start_date, end_date, to_number,
    )
    builder = ReportBuilder()
    report  = await builder.build_range_report(
        plant_id=plant_id,
        start_date=start_date,
        end_date=end_date,
    )
    whatsapp = WhatsAppService()

    if report.get("pdf_url"):
        period  = f"{start_date.strftime('%d-%m-%Y')} → {end_date.strftime('%d-%m-%Y')}"
        whatsapp.send_report(
            to_number=to_number,
            message=(
                f"📊 *Solar Report* — {period}\n"
                "📄 Your PDF report is attached below."
            ),
            report_url=report["pdf_url"],
        )
    else:
        whatsapp.send_report(to_number=to_number, message=report["message"])

    logger.info(
        "Range report sent: plant=%s %s → %s", plant_id, start_date, end_date
    )


async def process_custom_report(
    plant_id: UUID,
    start_date: date,
    end_date: date,
    phone: str,
    tenant_id: UUID | None = None,
) -> None:
    """Thin wrapper kept for backward compatibility."""
    await process_and_send_range_report(
        plant_id=plant_id,
        to_number=phone,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
    )


# ─────────────────────────────────────────────────────────────
# Report-flow handlers
# ─────────────────────────────────────────────────────────────

async def handle_report_menu(
    clean_phone: str,
    original_body: str = "",
) -> None:
    whatsapp = WhatsAppService()
    try:
        user = await query_user_by_clean_phone(clean_phone)
        if not user or not user.get("is_active"):
            msg = await human_reply(
                HumanSituation.ERROR_FALLBACK,
                user_message=original_body,
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        plants    = await WhatsAppReportQueries.get_user_report_plants(user)
        tenant_id = user.get("tenant_id")

        if not plants:
            msg = await human_reply(
                HumanSituation.NO_PLANTS,
                user_message=original_body,
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        if len(plants) == 1:
            plant_id_str  = str(plants[0]["id"])
            tenant_id_str = str(tenant_id) if tenant_id else None
            today         = date.today()

            if original_body.strip():
                extracted = await extract_custom_report_request(original_body, today)
                logger.info(
                    "handle_report_menu: date pre-extraction for %r -> %r",
                    original_body, extracted,
                )
            else:
                extracted = None

            if extracted and extracted.get("is_custom_report"):
                start_raw = extracted.get("start_date")
                end_raw   = extracted.get("end_date")

                if start_raw and end_raw:
                    try:
                        start_date = date.fromisoformat(start_raw)
                        end_date   = date.fromisoformat(end_raw)
                    except ValueError:
                        start_date = end_date = None

                    if start_date and end_date:
                        if start_date > today or end_date > today:
                            msg = await human_reply(
                                HumanSituation.FUTURE_DATE,
                                user_message=original_body,
                                context={"date": start_raw},
                            )
                            whatsapp.send_report(
                                to_number=to_twilio_number(clean_phone), message=msg
                            )
                            return
                        if end_date < start_date:
                            msg = await human_reply(
                                HumanSituation.INVALID_DATE_RANGE,
                                user_message=original_body,
                                context={"start_date": start_raw, "end_date": end_raw},
                            )
                            whatsapp.send_report(
                                to_number=to_twilio_number(clean_phone), message=msg
                            )
                            return

                        session_clear(clean_phone)
                        msg = await human_reply(
                            HumanSituation.REPORT_REQUESTED,
                            user_message=original_body,
                        )
                        whatsapp.send_report(
                            to_number=to_twilio_number(clean_phone), message=msg
                        )
                        if start_date == end_date:
                            await process_and_send_report(
                                plant_id=UUID(plant_id_str),
                                to_number=to_twilio_number(clean_phone),
                                tenant_id=UUID(tenant_id_str) if tenant_id_str else None,
                                report_date=start_date,
                            )
                        else:
                            await process_and_send_range_report(
                                plant_id=UUID(plant_id_str),
                                to_number=to_twilio_number(clean_phone),
                                tenant_id=UUID(tenant_id_str) if tenant_id_str else None,
                                start_date=start_date,
                                end_date=end_date,
                            )
                        return

                elif start_raw and not end_raw:
                    try:
                        report_date = date.fromisoformat(start_raw)
                    except ValueError:
                        report_date = None

                    if report_date:
                        if report_date > today:
                            msg = await human_reply(
                                HumanSituation.FUTURE_DATE,
                                user_message=original_body,
                                context={"date": start_raw},
                            )
                            whatsapp.send_report(
                                to_number=to_twilio_number(clean_phone), message=msg
                            )
                            return
                        session_clear(clean_phone)
                        msg = await human_reply(
                            HumanSituation.REPORT_REQUESTED,
                            user_message=original_body,
                        )
                        whatsapp.send_report(
                            to_number=to_twilio_number(clean_phone), message=msg
                        )
                        await process_and_send_report(
                            plant_id=UUID(plant_id_str),
                            to_number=to_twilio_number(clean_phone),
                            tenant_id=UUID(tenant_id_str) if tenant_id_str else None,
                            report_date=report_date,
                        )
                        return

            session_save(
                clean_phone,
                step="awaiting_report_type",
                plant_id=plant_id_str,
                tenant_id=tenant_id_str,
            )
            whatsapp.send_report(
                to_number=to_twilio_number(clean_phone),
                message=MSG["report_menu"],
            )

        else:
            plant_list = "\n".join(
                f"*{i + 1}* — {p['plant_name']}  _{p.get('city') or ''}_"
                for i, p in enumerate(plants)
            )
            menu_msg = (
                f"📋 *Select a plant:*\n\n"
                f"{plant_list}\n\n"
                f"Reply with a number *(1 – {len(plants)})*."
            )
            session_save(
                clean_phone,
                step="awaiting_plant",
                plants=[
                    {
                        "id":   str(p["id"]),
                        "name": p["plant_name"],
                        "city": p.get("city") or "",
                    }
                    for p in plants
                ],
                tenant_id=str(tenant_id) if tenant_id else None,
            )
            whatsapp.send_report(
                to_number=to_twilio_number(clean_phone),
                message=menu_msg,
            )

    except Exception:
        logger.exception("handle_report_menu error for %s", clean_phone)
        msg = await human_reply(
            HumanSituation.ERROR_FALLBACK,
            user_message=original_body,
        )
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)


async def handle_plant_selection(clean_phone: str, choice: int) -> None:
    """User replied with a plant number from the multi-plant list."""
    whatsapp = WhatsAppService()
    try:
        ctx    = session_get(clean_phone)
        plants = ctx["plants"]

        if choice < 1 or choice > len(plants):
            plant_list = "\n".join(
                f"*{i + 1}* — {p['name']}" for i, p in enumerate(plants)
            )
            whatsapp.send_report(
                to_number=to_twilio_number(clean_phone),
                message=(
                    f"❌ Please reply with a number between 1 and {len(plants)}:\n\n"
                    f"{plant_list}"
                ),
            )
            return

        selected = plants[choice - 1]
        logger.info("Plant selected: %s by %s", selected["name"], clean_phone)

        session_save(
            clean_phone,
            step="awaiting_report_type",
            plant_id=selected["id"],
            tenant_id=ctx.get("tenant_id"),
        )
        whatsapp.send_report(
            to_number=to_twilio_number(clean_phone),
            message=MSG["report_menu"],
        )

    except Exception:
        logger.exception("handle_plant_selection error for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)


async def handle_report_type_selection(clean_phone: str, choice: int) -> None:
    """User picked 1/2/3/4/5 from the report-type menu."""
    whatsapp = WhatsAppService()
    try:
        ctx   = session_get(clean_phone)
        today = date.today()

        if choice == 5:
            session_save(
                clean_phone,
                step="awaiting_custom_date",
                plant_id=ctx["plant_id"],
                tenant_id=ctx.get("tenant_id"),
            )
            msg = await human_reply(HumanSituation.CUSTOM_PROMPT)
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        if choice == 3:
            start_date = today - timedelta(days=6)
            end_date   = today

        elif choice == 4:
            first_of_current = today.replace(day=1)
            end_date         = first_of_current - timedelta(days=1)
            start_date       = end_date.replace(day=1)

        if choice in (3, 4):
            session_clear(clean_phone)
            msg = await human_reply(HumanSituation.REPORT_REQUESTED)
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            await process_and_send_range_report(
                plant_id=UUID(ctx["plant_id"]),
                to_number=to_twilio_number(clean_phone),
                tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
                start_date=start_date,
                end_date=end_date,
            )
            return

        report_date = {
            1: today,
            2: today - timedelta(days=1),
        }.get(choice)

        if not report_date:
            whatsapp.send_report(
                to_number=to_twilio_number(clean_phone),
                message=MSG["report_menu"],
            )
            return

        session_clear(clean_phone)
        msg = await human_reply(HumanSituation.REPORT_REQUESTED)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
        await process_and_send_report(
            plant_id=UUID(ctx["plant_id"]),
            to_number=to_twilio_number(clean_phone),
            tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
            report_date=report_date,
        )

    except Exception:
        logger.exception("handle_report_type_selection error for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)


async def handle_custom_date(clean_phone: str, raw: str) -> None:
    whatsapp = WhatsAppService()
    try:
        ctx   = session_get(clean_phone)
        today = date.today()

        parsed_range = _parse_date_range(raw)
        if parsed_range:
            start_date, end_date = parsed_range

            if start_date > today or end_date > today:
                msg = await human_reply(
                    HumanSituation.FUTURE_DATE,
                    user_message=raw,
                    context={"date": raw.strip()[:40]},
                )
                whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
                return

            if end_date < start_date:
                msg = await human_reply(
                    HumanSituation.INVALID_DATE_RANGE,
                    user_message=raw,
                    context={
                        "start_date": str(start_date),
                        "end_date":   str(end_date),
                    },
                )
                whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
                return

            session_clear(clean_phone)
            msg = await human_reply(HumanSituation.REPORT_REQUESTED, user_message=raw)
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            if start_date == end_date:
                await process_and_send_report(
                    plant_id=UUID(ctx["plant_id"]),
                    to_number=to_twilio_number(clean_phone),
                    tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
                    report_date=start_date,
                )
            else:
                await process_and_send_range_report(
                    plant_id=UUID(ctx["plant_id"]),
                    to_number=to_twilio_number(clean_phone),
                    tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
                    start_date=start_date,
                    end_date=end_date,
                )
            return

        report_date = _parse_date(raw)
        if report_date:
            if report_date > today:
                msg = await human_reply(
                    HumanSituation.FUTURE_DATE,
                    user_message=raw,
                    context={"date": raw.strip()[:40]},
                )
                whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
                return

            session_clear(clean_phone)
            msg = await human_reply(HumanSituation.REPORT_REQUESTED, user_message=raw)
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            await process_and_send_report(
                plant_id=UUID(ctx["plant_id"]),
                to_number=to_twilio_number(clean_phone),
                tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
                report_date=report_date,
            )
            return

        msg = await human_reply(
            HumanSituation.INVALID_DATE,
            user_message=raw,
            context={"bad_input": raw.strip()[:40]},
        )
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)

    except Exception:
        logger.exception("handle_custom_date error for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)


async def handle_custom_start_date(clean_phone: str, raw: str) -> None:
    whatsapp = WhatsAppService()
    try:
        ctx   = session_get(clean_phone)
        today = date.today()

        parsed_range = _parse_date_range(raw)
        if parsed_range:
            start_date, end_date = parsed_range
            if start_date > today or end_date > today:
                msg = await human_reply(
                    HumanSituation.FUTURE_DATE,
                    user_message=raw,
                    context={"date": raw.strip()[:40]},
                )
                whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
                return
            if end_date < start_date:
                msg = await human_reply(
                    HumanSituation.INVALID_DATE_RANGE,
                    user_message=raw,
                    context={
                        "start_date": str(start_date),
                        "end_date":   str(end_date),
                    },
                )
                whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
                return
            session_clear(clean_phone)
            msg = await human_reply(HumanSituation.REPORT_REQUESTED, user_message=raw)
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            await process_and_send_range_report(
                plant_id=UUID(ctx["plant_id"]),
                to_number=to_twilio_number(clean_phone),
                tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
                start_date=start_date,
                end_date=end_date,
            )
            return

        start_date = _parse_date(raw)

        if not start_date:
            msg = await human_reply(
                HumanSituation.INVALID_DATE,
                user_message=raw,
                context={"bad_input": raw.strip()[:40]},
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        if start_date > today:
            msg = await human_reply(
                HumanSituation.FUTURE_DATE,
                user_message=raw,
                context={"date": raw.strip()[:40]},
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        session_save(
            clean_phone,
            step="awaiting_custom_end_date",
            plant_id=ctx["plant_id"],
            tenant_id=ctx.get("tenant_id"),
            custom_start=str(start_date),
        )
        msg = await human_reply(HumanSituation.CUSTOM_PROMPT, user_message=raw)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)

    except Exception:
        logger.exception("handle_custom_start_date error for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)


async def handle_custom_end_date(clean_phone: str, raw: str) -> None:
    whatsapp = WhatsAppService()
    try:
        ctx        = session_get(clean_phone)
        end_date   = _parse_date(raw)
        start_date = date.fromisoformat(ctx["custom_start"])

        if not end_date:
            msg = await human_reply(
                HumanSituation.INVALID_DATE,
                user_message=raw,
                context={"bad_input": raw.strip()[:40]},
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        if end_date > date.today():
            msg = await human_reply(
                HumanSituation.FUTURE_DATE,
                user_message=raw,
                context={"date": raw.strip()[:40]},
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        if end_date < start_date:
            msg = await human_reply(
                HumanSituation.INVALID_DATE_RANGE,
                user_message=raw,
                context={
                    "start_date": str(start_date),
                    "end_date":   str(end_date),
                },
            )
            whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
            return

        session_clear(clean_phone)
        msg = await human_reply(HumanSituation.REPORT_REQUESTED, user_message=raw)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
        await process_and_send_range_report(
            plant_id=UUID(ctx["plant_id"]),
            to_number=to_twilio_number(clean_phone),
            tenant_id=UUID(ctx["tenant_id"]) if ctx.get("tenant_id") else None,
            start_date=start_date,
            end_date=end_date,
        )

    except Exception:
        logger.exception("handle_custom_end_date error for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        whatsapp.send_report(to_number=to_twilio_number(clean_phone), message=msg)
