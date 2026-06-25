"""
app/handlers/faq_handler.py

FAQ-related WhatsApp message flow handlers.
"""

from app.core.logger import logger
from app.agents.faq_agent import answer_faq
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.helper.whatsapp_utils import send_message, send_welcome


async def handle_faq_query(clean_phone: str, query: str) -> None:
    try:
        result = await answer_faq(query)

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
