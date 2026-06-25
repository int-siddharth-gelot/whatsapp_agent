"""
app/helper/handler.py

Session management, phone normalisation, and all WhatsApp message handlers.

Session step values:
    "awaiting_menu_choice"       — user got welcome menu, waiting for keyword
    "awaiting_report_type"       — user sent REPORT, waiting for 1-5
    "awaiting_plant"             — multiple plants, waiting for selection
    "awaiting_custom_date"       — combined single-message custom date/range
    "awaiting_custom_start_date" — fallback: waiting for start date only
    "awaiting_custom_end_date"   — fallback: waiting for end date only
    "awaiting_support_choice"    — user got support menu, waiting for 1 or 2
    "awaiting_ticket_plant"      — multiple plants, waiting for ticket plant selection
    "awaiting_ticket_title"      — waiting for ticket title
    "awaiting_ticket_description"— waiting for ticket description
    "awaiting_ticket_image"      — waiting for image or skip
"""

import os
import re
import time as _time
from datetime import date, datetime, timedelta
from uuid import UUID

from app.core.logger import logger
from app.helper.constant import MSG
from app.helper.human_reponse import HumanSituation, human_reply
from app.repository.whatsapp_report_queries import WhatsAppReportQueries
from app.services.report_builder import ReportBuilder
from app.services.ticket_service import create_ticket
from app.services.whatsapp_service import WhatsAppService
from app.utils.pdf_generator import PDFGenerator
from app.utils.whatsapp_sender_service import WhatsAppSender
from app.pipeline_vector.retirval import FaqRetriever
import httpx

_faq_retriever = FaqRetriever()

# ─────────────────────────────────────────────────────────────
# Phone normalisation — single source of truth
# "whatsapp:+918238253101"  →  "8238253101"
# ─────────────────────────────────────────────────────────────

def normalize_phone(phone: str) -> str:
    """Returns the 10-digit local number used as the DB / session key."""
    clean = phone.replace("whatsapp:", "").strip().lstrip("+")
    if len(clean) > 10:
        clean = clean[-10:]
    return clean


def to_twilio_number(clean_phone: str) -> str:
    """Returns full Twilio WhatsApp address: whatsapp:+91XXXXXXXXXX"""
    return f"whatsapp:+91{clean_phone}"


# ─────────────────────────────────────────────────────────────
# In-process session store  (keyed by normalised phone)
# ─────────────────────────────────────────────────────────────

_SESSION: dict[str, dict] = {}
_TTL_SEC = 600  # 5-minute idle timeout


def session_save(phone: str, **kwargs) -> None:
    """Persist / update session data for *phone*."""
    _SESSION[phone] = {**kwargs, "expires_at": _time.time() + _TTL_SEC}


def session_get(phone: str) -> dict | None:
    """Return current session dict or None if absent / expired."""
    ctx = _SESSION.get(phone)
    if not ctx:
        return None
    if _time.time() > ctx["expires_at"]:
        _SESSION.pop(phone, None)
        return None
    return ctx


def session_clear(phone: str) -> None:
    """Delete the session for *phone*."""
    _SESSION.pop(phone, None)


# ─────────────────────────────────────────────────────────────
# DB helper
# ─────────────────────────────────────────────────────────────

async def query_user_by_clean_phone(clean: str) -> dict | None:
    return await WhatsAppReportQueries.get_user_by_clean_phone(clean)


# ─────────────────────────────────────────────────────────────
# Date parsing helpers
# ─────────────────────────────────────────────────────────────

def _parse_date(raw: str) -> date | None:
    """Try multiple date formats; return a date object or None."""
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


_RANGE_RE = re.compile(
    r"(\d{1,4}[-/]\d{1,2}[-/]\d{2,4})"
    r"\s*(?:to|TO|→|-|–|—)\s*"
    r"(\d{1,4}[-/]\d{1,2}[-/]\d{2,4})",
)

def _parse_date_range(raw: str) -> tuple[date, date] | None:
    """
    Parse a one-shot date-range string like "01-06-2026 to 15-06-2026".
    Returns (start_date, end_date) on success, None otherwise.
    """
    m = _RANGE_RE.search(raw.strip())
    if not m:
        return None
    start = _parse_date(m.group(1))
    end   = _parse_date(m.group(2))
    if start and end:
        return start, end
    return None

# ─────────────────────────────────────────────────────────────
# Low-level send helpers
# ─────────────────────────────────────────────────────────────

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


async def send_message(clean_phone: str, message: str) -> None:
    """Send a plain text message to *clean_phone*."""
    try:
        twilio_to = to_twilio_number(clean_phone)
        logger.info("send_message: sending to=%s", twilio_to)
        result = WhatsAppService().send_report(to_number=twilio_to, message=message)
        logger.info("send_message: success sid=%s", result.get("sid"))
    except Exception:
        logger.exception("send_message failed for %s", clean_phone)

# ─────────────────────────────────────────────────────────────
# FAQ handler
# ─────────────────────────────────────────────────────────────
async def handle_faq_query(clean_phone: str, query: str) -> None:
    try:
        result = await _faq_retriever.best_answer(query)

        if result and result.get("answer"):
            answer = result["answer"].strip()
            source_file = result.get("source_file")
            page = result.get("page")

            # Build the reference line ourselves, in one consistent
            # format, instead of relying on the LLM to embed a
            # citation inline (which previously produced things like
            # "(Source: user_manual_1.pdf, page 87)" awkwardly stitched
            # into the middle of a sentence). Omit the line entirely
            # if there's no source on record (e.g. a raw-chunk
            # fallback with missing metadata) rather than show
            # "Source: unknown".
            reference_line = ""
            if source_file:
                reference_line = f"\n\n📄 _Source: {source_file}"
                if page:
                    reference_line += f", page {page}"
                reference_line += "_"

            msg = (
                f"{answer}"
                f"{reference_line}\n\n"
                f"_Type *Hi* to return to the main menu._"
            )
            await send_message(clean_phone, msg)

        else:
            await send_message(
                clean_phone,
                "I couldn't find an answer to that.\n\n"
                "Here's what I can help you with:",
            )
            await send_welcome(clean_phone)

    except Exception:
        logger.exception(
            "handle_faq_query failed for %s query=%r", clean_phone, query
        )
        await send_welcome(clean_phone)


async def send_session_expired_and_welcome(clean_phone: str) -> None:
    """
    Notify the user their session expired, then immediately re-send the
    welcome menu so they don't need to type anything extra.
    """
    try:
        msg = await human_reply(HumanSituation.SESSION_EXPIRED)
        await send_message(clean_phone, msg)
        await send_welcome(clean_phone)
    except Exception:
        logger.exception("send_session_expired_and_welcome failed for %s", clean_phone)


# ─────────────────────────────────────────────────────────────
# Report-flow handlers
# ─────────────────────────────────────────────────────────────

async def handle_report_menu(
    clean_phone: str,
    original_body: str = "",
) -> None:
    from app.helper.intenet_resolver import extract_custom_report_request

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


# ─────────────────────────────────────────────────────────────
# Core report builders
# ─────────────────────────────────────────────────────────────

def _kwh_summary(report: dict) -> str:
    kwh = report.get("total_kwh") or report.get("total_generation")
    if kwh is None:
        return ""
    try:
        return f"⚡ Total generation: *{float(kwh):.1f} kWh*\n"
    except (ValueError, TypeError):
        return ""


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
        show_hierarchy=True,
    )
    whatsapp = WhatsAppService()

    if report.get("pdf_url"):
        summary = _kwh_summary(report)
        whatsapp.send_report(
            to_number=to_number,
            message=(
                f"☀️ *Solar Report* — {report_date.strftime('%d-%m-%Y')}\n"
                f"{summary}\n"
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
        summary = _kwh_summary(report)
        whatsapp.send_report(
            to_number=to_number,
            message=(
                f"📊 *Solar Report* — {period}\n"
                f"{summary}\n"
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

## plant status
async def handle_status_query(clean_phone: str) -> None:
    try:
        user = await query_user_by_clean_phone(clean_phone)
        if not user or not user.get("is_active"):
            msg = await human_reply(HumanSituation.ERROR_FALLBACK)
            await send_message(clean_phone,msg)

        plants = await WhatsAppReportQueries.get_user_report_plants(user)

        if not plants:
            msg = await human_reply(HumanSituation.NO_PLANTS)
            await send_message(clean_phone,msg)
            return
        
        builder = ReportBuilder()

        if len(plants) == 1:
            result = await builder.build_plant_status_message(plants[0]["id"])
        else:
            plant_ids = [p["id"] for p in plants]
            result = await builder.build_plant_status_summary(plant_ids)

        await send_message(clean_phone,result["message"])
    
    except Exception:
        logger.exception("handle_plant_status_query failed for %s",clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone,msg)

# ─────────────────────────────────────────────────────────────
# Support handlers
# ─────────────────────────────────────────────────────────────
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


# ─────────────────────────────────────────────────────────────
# Ticket handlers
# ─────────────────────────────────────────────────────────────
async def handle_ticket_start(clean_phone: str) -> None:
    """
    Entry point for ticket flow.
    - 1 plant  → skip plant selection, go straight to title
    - N plants → show plant selection menu first
    """
    try:
        user = await query_user_by_clean_phone(clean_phone)
        if not user or not user.get("is_active"):
            msg = await human_reply(HumanSituation.ERROR_FALLBACK)
            await send_message(clean_phone, msg)
            return

        plants    = await WhatsAppReportQueries.get_user_report_plants(user)
        tenant_id = str(user.get("tenant_id")) if user.get("tenant_id") else None

        if not plants:
            msg = await human_reply(HumanSituation.NO_PLANTS)
            await send_message(clean_phone, msg)
            return

        if len(plants) == 1:
            session_save(
                clean_phone,
                step="awaiting_ticket_title",
                plant_id=str(plants[0]["id"]),
                plant_name=plants[0]["plant_name"],
                tenant_id=tenant_id,
            )
            await send_message(clean_phone, MSG["ticket_start"])

        else:
            plant_list = "\n".join(
                f"*{i + 1}* — {p['plant_name']}  _{p.get('city') or ''}_"
                for i, p in enumerate(plants)
            )
            session_save(
                clean_phone,
                step="awaiting_ticket_plant",
                tenant_id=tenant_id,
                plants=[
                    {
                        "id":   str(p["id"]),
                        "name": p["plant_name"],
                        "city": p.get("city") or "",
                    }
                    for p in plants
                ],
            )
            await send_message(
                clean_phone,
                f"🏭 *Which plant has the issue?*\n\n"
                f"{plant_list}\n\n"
                f"Reply with a number *(1 – {len(plants)})*.",
            )

    except Exception:
        logger.exception("handle_ticket_start failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)


async def handle_ticket_plant_selection(clean_phone: str, choice: int) -> None:
    """User picked which plant has the problem."""
    try:
        ctx    = session_get(clean_phone)
        plants = ctx["plants"]

        if choice < 1 or choice > len(plants):
            plant_list = "\n".join(
                f"*{i + 1}* — {p['name']}" for i, p in enumerate(plants)
            )
            await send_message(
                clean_phone,
                f"❌ Please reply with a number between 1 and {len(plants)}:\n\n{plant_list}",
            )
            return

        selected = plants[choice - 1]
        logger.info(
            "handle_ticket_plant_selection: %s selected plant=%s",
            clean_phone, selected["name"],
        )

        session_save(
            clean_phone,
            step="awaiting_ticket_title",
            plant_id=selected["id"],
            plant_name=selected["name"],
            tenant_id=ctx.get("tenant_id"),
        )
        await send_message(clean_phone, MSG["ticket_start"])

    except Exception:
        logger.exception("handle_ticket_plant_selection failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)


async def handle_ticket_title(clean_phone: str, raw: str) -> None:
    """Validate and store ticket title, ask for description."""
    try:
        if len(raw.strip()) < 5:
            msg = await human_reply(HumanSituation.TICKET_INVALID_TITLE, user_message=raw)
            await send_message(clean_phone, msg)
            return

        ctx = session_get(clean_phone)
        session_save(
            clean_phone,
            step="awaiting_ticket_description",
            plant_id=ctx["plant_id"],
            plant_name=ctx["plant_name"],
            tenant_id=ctx.get("tenant_id"),
            ticket_title=raw.strip()[:80],
        )
        msg = await human_reply(HumanSituation.TICKET_DESCRIPTION_PROMPT, user_message=raw)
        await send_message(clean_phone, msg)

    except Exception:
        logger.exception("handle_ticket_title failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        await send_message(clean_phone, msg)


async def handle_ticket_description(clean_phone: str, raw: str) -> None:
    """Validate and store description, ask for image."""
    try:
        if len(raw.strip()) < 10:
            msg = await human_reply(HumanSituation.TICKET_INVALID_DESCRIPTION, user_message=raw)
            await send_message(clean_phone, msg)
            return

        ctx = session_get(clean_phone)
        session_save(
            clean_phone,
            step="awaiting_ticket_image",
            plant_id=ctx["plant_id"],
            plant_name=ctx["plant_name"],
            tenant_id=ctx.get("tenant_id"),
            ticket_title=ctx["ticket_title"],
            ticket_description=raw.strip(),
        )
        msg = await human_reply(HumanSituation.TICKET_IMAGE_PROMPT, user_message=raw)
        await send_message(clean_phone, msg)

    except Exception:
        logger.exception("handle_ticket_description failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        await send_message(clean_phone, msg)


async def handle_ticket_image(clean_phone: str, raw: str, media_url: str) -> None:
    """
    Accept image OR skip, validate session, then create ticket safely.
    """

    try:
        ctx = session_get(clean_phone)

        # -----------------------------
        # 1. SESSION VALIDATION
        # -----------------------------
        if not ctx:
            await send_message(clean_phone, "⚠️ Session expired. Please start again.")
            return

        required_keys = ["plant_id", "plant_name", "ticket_title", "ticket_description"]
        for key in required_keys:
            if not ctx.get(key):
                await send_message(clean_phone, f"⚠️ Missing {key}. Please restart ticket flow.")
                return

        user = await query_user_by_clean_phone(clean_phone)

        if not user:
            await send_message(clean_phone, "⚠️ User not found.")
            return

        # -----------------------------
        # 2. ATTACHMENT HANDLING
        # -----------------------------
        attachment_ids = []

        text = (raw or "").strip().lower()

        # CASE 1: USER SENT IMAGE
        if media_url:
            attachment_ids = [media_url]

        # CASE 2: USER SKIPPED IMAGE
        elif text == "skip":
            attachment_ids = None

        # CASE 3: INVALID INPUT
        else:
            msg = await human_reply(
                HumanSituation.TICKET_IMAGE_PROMPT,
                user_message=raw,
            )
            await send_message(clean_phone, msg)
            return

        # -----------------------------
        # 3. CREATE TICKET (ONLY NOW)
        # -----------------------------
        ticket_result = await create_ticket(
            email=user.get("email") or "",
            phone_number=clean_phone,
            plant_id=ctx["plant_id"],
            plant_name=ctx["plant_name"],
            title=ctx["ticket_title"],
            description=ctx["ticket_description"],
            attachment_ids=attachment_ids,
            created_by=user.get("id"),
            user_full_name=user.get("full_name")
        )
        
        logger.info("Ticket Result = %s",ticket_result)

        ticket_number = ticket_result.get("ticket_number")
        
        # -----------------------------
        # 4. CLEAN SESSION
        # -----------------------------
        session_clear(clean_phone)

        if ticket_number:
            msg = MSG["ticket_created"].format(ticket_number=ticket_number)
            await send_message(clean_phone, msg)
        else:
            await send_message(clean_phone, MSG["ticket_created_no_number"])
            

        logger.info(
            "Ticket created successfully | phone=%s plant=%s",
            clean_phone,
            ctx["plant_name"],
        )

    except httpx.HTTPStatusError as e:
        logger.error(
            "Ticket API error [%s] for %s",
            e.response.status_code,
            clean_phone,
        )

        msg = await human_reply(
            HumanSituation.ERROR_FALLBACK,
            user_message=raw,
        )
        await send_message(clean_phone, msg)

    except Exception:
        logger.exception("handle_ticket_image failed for %s", clean_phone)
        msg = await human_reply(
            HumanSituation.ERROR_FALLBACK,
            user_message=raw,
        )
        await send_message(clean_phone, msg)
        
# ─────────────────────────────────────────────────────────────
# Account handler
# ─────────────────────────────────────────────────────────────

async def handle_user_profile_query(clean_phone: str) -> None:
    whatsapp = WhatsAppService()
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