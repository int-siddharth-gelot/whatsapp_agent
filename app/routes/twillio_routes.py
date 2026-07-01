import os
import re
import time
import asyncio
import tempfile
from datetime import date
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import Response

from app.core.logger import logger
from app.helper.constant import MSG, TICKET_NUMBER_REGEX

# ── Agents (LLM / intent / retrieval) ────────────────────────
from app.agents.report_date_agent import (
    is_greeting,
    resolve_intent,
    extract_custom_report_request,
    MENU_CHOICE_OPTIONS,
    REPORT_TYPE_OPTIONS,
)

# ── Helper utilities ──────────────────────────────────────────
from app.helper.phone_utils import normalize_phone, to_twilio_number
from app.helper.session import session_get, session_save, session_clear
from app.helper.whatsapp_utils import query_user_by_clean_phone, send_message, send_welcome

# ── Handlers (message-flow orchestration) ────────────────────
from app.handlers.faq_handler import handle_faq_query
from app.handlers.report_handler import (
    handle_report_menu,
    handle_report_type_selection,
    handle_plant_selection,
    handle_custom_date,
    handle_custom_start_date,
    handle_custom_end_date,
    process_and_send_range_report,
    process_and_send_report,
)
from app.handlers.status_handler import handle_status_query
from app.handlers.support_handler import send_support_menu, handle_support_choice
from app.handlers.profile_handler import handle_user_profile_query
from app.handlers.ticket_handler import (
    handle_ticket_start,
    handle_ticket_plant_selection,
    handle_ticket_title,
    handle_ticket_description,
    handle_ticket_image,
    handle_ticket_submenu,          # NEW — Create /   sub-menu
    handle_ticket_submenu_choice,   # NEW — routes sub-menu choice
    handle_ticket_number_input,     # NEW — validates ticket number for status check
    handle_get_ticket,              # NEW — used by free-text ticket-number detection
)

from app.services.voice_service import SpeechToTextService

router = APIRouter()


# ─────────────────────────────────────────────────────────────
# Voice-to-text configuration
# ─────────────────────────────────────────────────────────────
#
# WhatsApp voice notes arrive via Twilio as media attachments. Twilio's
# media CDN requires the Account SID / Auth Token for authenticated
# download, so those are pulled from the environment rather than
# hard-coded.

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")

# Content-Types Twilio uses for WhatsApp voice notes / audio attachments.
# Anything outside this set is treated as a non-audio attachment (e.g. an
# image sent during the ticket-image step) and is left completely
# untouched by the voice pipeline below.
AUDIO_CONTENT_TYPES = {
    "audio/ogg",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/webm",
}

# Maps a Twilio Content-Type to a sane local file extension so
# Faster-Whisper (via ffmpeg) can correctly sniff the container format.
_AUDIO_SUFFIX_BY_CONTENT_TYPE = {
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/webm": ".webm",
}

# Singleton Faster-Whisper backed transcription service. Loading the model
# is expensive, so it is instantiated once at module import time and
# reused across every request/worker lifetime.
speech_service = SpeechToTextService()


def _queue_main_menu_action(
    background_tasks: BackgroundTasks,
    choice: str | None,
    clean_phone: str,
    body: str,
) -> bool:
    """
    Queue the handler for a resolved main-menu choice.

    Returns True when the message was claimed by a menu action. Keeping this
    tiny router in one place prevents menu words like "ticket" from falling
    through into manual/PDF retrieval when the session is missing or stale.
    """
    if choice == "REPORT":
        background_tasks.add_task(handle_report_menu, clean_phone, body)
        return True
    if choice == "TICKET":
        background_tasks.add_task(handle_ticket_submenu, clean_phone)
        return True
    if choice == "PLANT STATUS":
        background_tasks.add_task(handle_status_query, clean_phone)
        return True
    if choice == "SUPPORT":
        background_tasks.add_task(send_support_menu, clean_phone)
        return True
    if choice == "MY ACCOUNT":
        background_tasks.add_task(handle_user_profile_query, clean_phone)
        return True
    return False


def _resolve_ticket_submenu_choice(body_upper: str) -> int | None:
    """Resolve ticket submenu replies in English/Hinglish as well as digits."""
    normalized = re.sub(r"\s+", " ", body_upper).strip()
    if normalized.isdigit() and int(normalized) in (1, 2):
        return int(normalized)

    create_words = {
        "CREATE", "CREATE TICKET", "NEW", "NEW TICKET", "RAISE TICKET",
        "LOG TICKET", "OPEN TICKET", "NAYA", "NAYA TICKET", "BANANA",
        "TICKET BANAO", "ISSUE LOG", "COMPLAINT",
    }
    status_words = {
        "STATUS", "TICKET STATUS", "CHECK STATUS", "CHECK TICKET",
        "OLD TICKET", "EXISTING TICKET", "TICKET CHECK", "STATUS CHECK",
        "STHITI", "TICKET KI STATUS",
    }

    if normalized in create_words:
        return 1
    if normalized in status_words:
        return 2
    return None


# ─────────────────────────────────────────────────────────────
# Voice note helpers
# ─────────────────────────────────────────────────────────────

def _is_voice_message(num_media: str, content_type: str) -> bool:
    """
    Determine whether an inbound Twilio webhook payload represents a
    voice note, based on Twilio's NumMedia / MediaContentType0 fields.
    """
    has_media = num_media.isdigit() and int(num_media) > 0
    return has_media and content_type.lower() in AUDIO_CONTENT_TYPES


def _normalize_transcript(text: str) -> str:
    """
    Strip punctuation and extra whitespace from a Whisper transcript.

    Faster-Whisper frequently appends punctuation to otherwise clean
    words (e.g. "Hello." → "Hello", "Hi!" → "Hi").  Normalising here
    ensures downstream checks like is_greeting() receive plain text
    regardless of the model's punctuation choices.
    """
    return re.sub(r"[^\w\s]", "", text).strip()


async def _download_twilio_media(media_url: str) -> bytes:
    """
    Download raw media bytes from Twilio's authenticated media CDN.

    Twilio media URLs require Basic Auth using the account's SID/Token,
    the same credentials used to authenticate outbound API calls.
    """
    async with httpx.AsyncClient(timeout=30.0,follow_redirects=True) as client:
        response = await client.get(
            media_url,
            auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
        )
        response.raise_for_status()
        return response.content


async def _transcribe_voice_note(media_url: str, content_type: str) -> str:
    """
    Download a WhatsApp voice note from Twilio and transcribe it to plain
    text using the Faster-Whisper backed SpeechToTextService.

    The audio is written to a temporary file (Faster-Whisper/ffmpeg need a
    real file path) and that file is always removed afterwards, whether
    transcription succeeds or fails.

    The returned transcript is normalised via _normalize_transcript() so
    callers always receive punctuation-free plain text.
    """
    suffix = _AUDIO_SUFFIX_BY_CONTENT_TYPE.get(content_type.lower(), ".ogg")
    audio_bytes = await _download_twilio_media(media_url)

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp_file:
            tmp_file.write(audio_bytes)
            tmp_path = tmp_file.name

        transcript = await asyncio.to_thread(speech_service.transcribe, tmp_path)
        return _normalize_transcript(transcript or "")
    finally:
        # SpeechToTextService.transcribe() already removes the temp file
        # itself (in its own finally block) once Whisper is done with it,
        # so this is just a safety net for paths where transcribe() never
        # got a chance to run (e.g. the download itself failed).
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                logger.warning("Voice note temp file cleanup failed: %s", tmp_path)


# ─────────────────────────────────────────────────────────────
# GET /user/exists/{phone}
# ─────────────────────────────────────────────────────────────
@router.get("/user/exists/{phone:path}")
async def user_exists(phone: str):
    clean  = normalize_phone(phone)
    logger.info("user_exists: raw=%r clean=%r", phone, clean)
    user   = await query_user_by_clean_phone(clean)
    exists = user is not None
    logger.info("user_exists: exists=%s", exists)
    return {"exists": exists, "phone": clean}


# ─────────────────────────────────────────────────────────────
# POST /twilio/whatsapp
# ─────────────────────────────────────────────────────────────
@router.post("/twilio/whatsapp")
async def twilio_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
):
    try:
        form        = await request.form()
        from_number = (form.get("From") or "").strip()
        body        = (form.get("Body") or "").strip()
        media_url   = (form.get("MediaUrl0") or "").strip()
        num_media   = (form.get("NumMedia") or "0").strip()
        content_type = (form.get("MediaContentType0") or "").strip()
        clean_phone = normalize_phone(from_number)

        logger.info(
            "Incoming: clean=%s body=%r num_media=%s content_type=%r has_media=%s",
            clean_phone, body, num_media, content_type, bool(media_url),
        )

        # ── Guard: completely empty webhook payload ────────────
        # Twilio sometimes fires a webhook with an empty body AND no media
        # (num_media=0, media_url='').  This happens with certain WhatsApp
        # voice-note delivery edge cases where the audio POST and the
        # text-body POST arrive as two separate webhooks and one of them
        # carries nothing actionable.  Silently acknowledge and return so
        # we never hit is_greeting("") → False → "session expired" for a
        # user who simply sent a voice note.
        if not body and not media_url:
            logger.info(
                "Empty body and no media from %s — ignoring silently.",
                clean_phone,
            )
            return Response(content="OK", status_code=200)

        # Session is looked up here (rather than after voice handling) so
        # the voice pipeline below can know which step the user is in.
        # This matters specifically for `awaiting_ticket_image`: that step
        # owns `media_url` for actual photo uploads, so a stray voice note
        # sent during that step must NOT be transcribed-and-substituted —
        # doing so would hand the audio CDN URL to handle_ticket_image as
        # if it were a photo. Every other step is unaffected and still
        # gets full voice-to-text support.
        ctx  = session_get(clean_phone)
        step = ctx.get("step") if ctx else None
        logger.info("Session: ctx=%s step=%r", ctx, step)

        # ── Voice note detection & transcription ──────────────
        # If the inbound message is a WhatsApp voice note (audio media),
        # transcribe it with Faster-Whisper and replace `body` with the
        # transcript so every existing handler below runs exactly as if
        # the user had typed the message themselves. Text messages and
        # non-audio media (e.g. an image for the ticket-image step) skip
        # this block entirely and flow through unchanged.
        is_voice = (
            step != "awaiting_ticket_image"
            and _is_voice_message(num_media, content_type)
        )
        logger.info("Voice detected: %s", is_voice)

        if is_voice:
            transcription_start = time.monotonic()
            logger.info(
                "Transcription started: clean=%s media_url=%s content_type=%s",
                clean_phone, media_url, content_type,
            )
            try:
                transcript = await _transcribe_voice_note(media_url, content_type)
                elapsed_ms = (time.monotonic() - transcription_start) * 1000

                if not transcript:
                    logger.warning(
                        "Transcription completed but produced empty text: "
                        "clean=%s elapsed_ms=%.1f",
                        clean_phone, elapsed_ms,
                    )
                    background_tasks.add_task(
                        send_message,
                        clean_phone,
                        "Unable to process your voice message. Please try again "
                        "or send a text message.",
                    )
                    return Response(content="OK", status_code=200)

                logger.info(
                    "Transcription completed: clean=%s elapsed_ms=%.1f transcript=%r",
                    clean_phone, elapsed_ms, transcript,
                )
                body = transcript

            except Exception as transcription_error:
                elapsed_ms = (time.monotonic() - transcription_start) * 1000
                logger.exception(
                    "Transcription error: clean=%s elapsed_ms=%.1f error=%s",
                    clean_phone, elapsed_ms, transcription_error,
                )
                background_tasks.add_task(
                    send_message,
                    clean_phone,
                    "Unable to process your voice message. Please try again "
                    "or send a text message.",
                )
                return Response(content="OK", status_code=200)

        # `body_upper` must be computed AFTER potential voice transcription
        # so digit/menu/keyword matching below sees the transcribed text,
        # not the (empty) original voice-note body.
        body_upper = body.upper().strip()

        logger.info(
            "Incoming (post-voice): clean=%s body=%r body_upper=%r has_media=%s",
            clean_phone, body, body_upper, bool(media_url),
        )

        # ── Free-text ticket-number detection ──────────────────
        # Lets a user check ticket status from anywhere by simply
        # mentioning a ticket number, e.g. "what is my ticket status
        # for TICKET-1234". Skipped while the user is actively inside
        # ticket creation (plant/title/description/image steps) so a
        # ticket number typed as part of a title or description isn't
        # misrouted into a status lookup.
        ticket_creation_steps = {
            "awaiting_ticket_plant",
            "awaiting_ticket_title",
            "awaiting_ticket_description",
            "awaiting_ticket_image",
        }
        ticket_match = TICKET_NUMBER_REGEX.search(body_upper)
        if ticket_match and step == "awaiting_ticket_number":
            logger.info(
                "Ticket number detected in ticket-status session: clean=%s ticket=%s",
                clean_phone, ticket_match.group(),
            )
            background_tasks.add_task(
                handle_ticket_number_input, clean_phone, body.strip()
            )
            return Response(content="OK", status_code=200)

        if ticket_match and step not in ticket_creation_steps:
            logger.info(
                "Free-text ticket number detected: clean=%s ticket=%s",
                clean_phone, ticket_match.group(),
            )
            background_tasks.add_task(
                handle_get_ticket, clean_phone, ticket_match.group()
            )
            return Response(content="OK", status_code=200)

        # ── No active session ─────────────────────────────────
        if not ctx:
            logger.info("No session for %s — looking up user …", clean_phone)
            user = await query_user_by_clean_phone(clean_phone)
            logger.info(
                "User lookup: found=%s is_active=%s",
                user is not None,
                user.get("is_active") if user else "N/A",
            )
            if user and user.get("is_active"):
                greeting = is_greeting(body)
                logger.info("Greeting check: body=%r is_greeting=%s", body, greeting)
                if greeting:
                    background_tasks.add_task(send_welcome, clean_phone)
                else:
                    choice = await resolve_intent(
                        body,
                        "awaiting_menu_choice",
                        MENU_CHOICE_OPTIONS,
                    )
                    logger.info("No-session menu choice resolved: %r -> %r", body, choice)
                    if not _queue_main_menu_action(
                        background_tasks, choice, clean_phone, body
                    ):
                        background_tasks.add_task(handle_faq_query, clean_phone, body)
                    
            else:
                logger.info(
                    "Ignored message from unregistered/inactive: %s", clean_phone
                )

        # ── Waiting for menu choice ───────────────────────────
        elif step == "awaiting_menu_choice":
            choice = await resolve_intent(body, step, MENU_CHOICE_OPTIONS)
            logger.info("Menu choice resolved: %r -> %r", body, choice)

            if not _queue_main_menu_action(background_tasks, choice, clean_phone, body):
                 background_tasks.add_task(handle_faq_query, clean_phone, body)


        # ── Waiting for report type (1-5) ─────────────────────
        elif step == "awaiting_report_type":
            today   = date.today()
            handled = False

            extracted = await extract_custom_report_request(body, today)
            logger.info("Date extraction result: %r", extracted)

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
                            background_tasks.add_task(
                                send_message, clean_phone, MSG["future_date_not_allowed"]
                            )
                            handled = True
                        elif end_date < start_date:
                            background_tasks.add_task(
                                send_message, clean_phone, MSG["invalid_date_range"]
                            )
                            handled = True
                        else:
                            session_clear(clean_phone)
                            background_tasks.add_task(
                                send_message, clean_phone, MSG["report_requested"]
                            )
                            if start_date == end_date:
                                background_tasks.add_task(
                                    process_and_send_report,
                                    plant_id=UUID(ctx["plant_id"]),
                                    to_number=to_twilio_number(clean_phone),
                                    tenant_id=(
                                        UUID(ctx["tenant_id"])
                                        if ctx.get("tenant_id")
                                        else None
                                    ),
                                    report_date=start_date,
                                )
                            else:
                                background_tasks.add_task(
                                    process_and_send_range_report,
                                    plant_id=UUID(ctx["plant_id"]),
                                    to_number=to_twilio_number(clean_phone),
                                    tenant_id=(
                                        UUID(ctx["tenant_id"])
                                        if ctx.get("tenant_id")
                                        else None
                                    ),
                                    start_date=start_date,
                                    end_date=end_date,
                                )
                            handled = True

                elif start_raw and not end_raw:
                    session_save(
                        clean_phone,
                        step="awaiting_custom_end_date",
                        plant_id=ctx["plant_id"],
                        tenant_id=ctx.get("tenant_id"),
                        custom_start=start_raw,
                    )
                    background_tasks.add_task(
                        send_message, clean_phone, MSG["custom_report_end_date"]
                    )
                    handled = True

            if not handled:
                choice = await resolve_intent(body, step, REPORT_TYPE_OPTIONS)
                logger.info("Report type resolved: %r -> %r", body, choice)

                if choice in ("1", "2", "3", "4", "5"):
                    background_tasks.add_task(
                        handle_report_type_selection, clean_phone, int(choice)
                    )
                else:
                    background_tasks.add_task(
                        send_message, clean_phone, MSG["report_menu"]
                    )

        # ── Waiting for plant selection (report) ──────────────
        elif step == "awaiting_plant":
            if body_upper.isdigit():
                background_tasks.add_task(
                    handle_plant_selection, clean_phone, int(body_upper)
                )
            else:
                background_tasks.add_task(
                    send_message, clean_phone, MSG["invalid_choice"]
                )

        # ── Waiting for support choice ────────────────────────
        elif step == "awaiting_support_choice":
            if body_upper.isdigit() and int(body_upper) in (1, 2, 3):
                background_tasks.add_task(
                    handle_support_choice, clean_phone, int(body_upper)
                )
            else:
                background_tasks.add_task(
                    send_message, clean_phone, MSG["invalid_choice"]
                )

        # ── Waiting for ticket sub-menu choice (Create vs Status) ──
        elif step == "awaiting_ticket_submenu":
            ticket_choice = _resolve_ticket_submenu_choice(body_upper)
            if ticket_choice in (1, 2):
                background_tasks.add_task(
                    handle_ticket_submenu_choice, clean_phone, ticket_choice
                )
            else:
                background_tasks.add_task(
                    send_message, clean_phone, MSG["ticket_menu"]
                )

        # ── Waiting for a ticket number (status check) ─────────────
        elif step == "awaiting_ticket_number":
            background_tasks.add_task(
                handle_ticket_number_input, clean_phone, body.strip()
            )

        # ── Waiting for ticket plant selection ────────────────
        elif step == "awaiting_ticket_plant":
            if body_upper.isdigit():
                background_tasks.add_task(
                    handle_ticket_plant_selection, clean_phone, int(body_upper)
                )
            else:
                background_tasks.add_task(
                    send_message, clean_phone, MSG["invalid_choice"]
                )

        # ── Waiting for ticket title ──────────────────────────
        elif step == "awaiting_ticket_title":
            background_tasks.add_task(
                handle_ticket_title, clean_phone, body.strip()
            )

        # ── Waiting for ticket description ────────────────────
        elif step == "awaiting_ticket_description":
            background_tasks.add_task(
                handle_ticket_description, clean_phone, body.strip()
            )

        # ── Waiting for ticket image or skip ──────────────────
        # `is_voice` is forced False for this step (see the guard above),
        # so `body`/`media_url` here are always the raw, untouched values
        # exactly as in the original implementation — voice notes never
        # overwrite an in-progress image upload.
        elif step == "awaiting_ticket_image":
            background_tasks.add_task(
                handle_ticket_image, clean_phone, body.strip(), media_url
            )

        # ── Legacy / custom date steps ────────────────────────
        elif step == "awaiting_custom_date":
            background_tasks.add_task(handle_custom_date, clean_phone, body.strip())

        elif step == "awaiting_custom_start_date":
            background_tasks.add_task(
                handle_custom_start_date, clean_phone, body.strip()
            )

        elif step == "awaiting_custom_end_date":
            background_tasks.add_task(
                handle_custom_end_date, clean_phone, body.strip()
            )

        return Response(content="OK", status_code=200)

    except Exception as e:
        logger.exception("Webhook error: %s", e)
        return Response(content="OK", status_code=200)


# ─────────────────────────────────────────────────────────────
# GET /report/session/{phone}
# ─────────────────────────────────────────────────────────────

@router.get("/report/session/{phone:path}")
async def check_report_session(phone: str):
    clean = normalize_phone(phone)
    ctx   = session_get(clean)
    return {"has_session": ctx is not None}
