
import httpx
from app.core.logger import logger
from app.agents.human_reply_agent import HumanSituation, human_reply
from app.helper.constant import MSG, TICKET_NUMBER_REGEX
from app.helper.session import session_clear, session_get, session_save
from app.helper.whatsapp_utils import query_user_by_clean_phone, send_message
from app.repository.whatsapp_report_queries import WhatsAppReportQueries
from app.services.ticket_service import create_ticket, get_ticket


async def handle_ticket_submenu(clean_phone: str) -> None:
    """
    Entry point when user picks "Ticket" from the main menu.
    Shows the Create / Check status sub-menu instead of jumping
    straight into ticket creation.
    """
    try:
        session_save(clean_phone, step="awaiting_ticket_submenu")
        await send_message(clean_phone, MSG["ticket_menu"])
    except Exception:
        logger.exception("handle_ticket_submenu failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)


async def handle_ticket_submenu_choice(clean_phone: str, choice: int) -> None:
    """
    User replied 1 (create) or 2 (check status) to the ticket sub-menu.
    """
    try:
        if choice == 1:
            await handle_ticket_start(clean_phone)
        elif choice == 2:
            session_save(clean_phone, step="awaiting_ticket_number")
            await send_message(clean_phone, MSG["ticket_number_prompt"])
        else:
            await send_message(clean_phone, MSG["invalid_choice"])
    except Exception:
        logger.exception("handle_ticket_submenu_choice failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK)
        await send_message(clean_phone, msg)


async def handle_ticket_number_input(clean_phone: str, raw: str) -> None:
    """
    User is expected to send a ticket number after choosing
    "Check ticket status" from the sub-menu. Validates the format and,
    if valid, clears the session and looks up the ticket.
    """
    try:
        match = TICKET_NUMBER_REGEX.search(raw.upper())
        if not match:
            await send_message(clean_phone, MSG["ticket_number_invalid"])
            return

        session_clear(clean_phone)
        await handle_get_ticket(clean_phone, match.group())
    except Exception:
        logger.exception("handle_ticket_number_input failed for %s", clean_phone)
        msg = await human_reply(HumanSituation.ERROR_FALLBACK, user_message=raw)
        await send_message(clean_phone, msg)


# ─────────────────────────────────────────────────────────────
# Ticket creation flow (unchanged)
# ─────────────────────────────────────────────────────────────
async def handle_ticket_start(clean_phone: str) -> None:
    """
    Entry point for ticket creation flow.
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

        logger.info("Ticket Result = %s", ticket_result)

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

## handle the get the ticket (for an get ticket)
async def handle_get_ticket(clean_phone: str, ticket_number: str):
    try:
        result = await get_ticket(ticket_number)

        ticket = result.get("ticket")

        if not ticket:
            await send_message(
                clean_phone,
                f"No ticket found with number * {ticket_number}"
            )
            return

        def _dig(d: dict, *keys, default="-"):
            for k in keys:
                val = d.get(k)
                if val:
                    return val
            return default

        message = (
            "Ticket Details \n\n"
            f"Ticket no : {_dig(ticket, 'ticket_number', 'ticketNumber')}\n"
            f"Title : {_dig(ticket, 'title', 'name')}\n"
            f"Description : {_dig(ticket, 'description')}\n"
            f"Plant : {_dig(ticket, 'plant_name', 'plantName')}\n"
            f"Status : {_dig(ticket, 'status')}\n"
            f"Priority : {_dig(ticket, 'priority')}\n"
            f"Created : {_dig(ticket, 'created_at', 'createdAt')}\n"
            f"Updated : {_dig(ticket, 'updated_at', 'updatedAt')}"
        )

        await send_message(clean_phone, message)

    except httpx.HTTPStatusError as e:
        logger.exception("HTTP error while fetching ticket")

        if e.response.status_code == 404:
            await send_message(
                clean_phone,
                f"Ticket *{ticket_number}* was not found."
            )
            return

        await send_message(
            clean_phone,
            "Unable to fetch ticket details. Please try again later."
        )

    except Exception:
        logger.exception("handle_get_ticket failed")

        await send_message(
            clean_phone,
            "Something went wrong while fetching your ticket."
        )