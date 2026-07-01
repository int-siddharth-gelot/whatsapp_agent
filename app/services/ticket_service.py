"""
app/services/ticket_service.py

Handles authentication and ticket creation.
Caches access token and refreshes automatically on 401.
"""

import logging
import os
import re
import asyncio
from typing import Optional, List

import httpx
from dotenv import load_dotenv
load_dotenv()
logger = logging.getLogger(__name__)
# -----------------------------
# SAFE ENV LOADER
# -----------------------------
def require_env(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise ValueError(f"{key} is not configured")
    return value
# -----------------------------
# ENV VARIABLES
# -----------------------------
USER_API_LOGIN_URL = os.getenv("TICKET_API_LOGIN_URL")  # Optional now since using x-api-key
TICKET_API_URL = require_env("TICKET_API_CREATE_URL")

USER_API_IDENTIFIER = os.getenv("TICKET_API_IDENTIFIER")
USER_API_PASSWORD = os.getenv("TICKET_API_PASSWORD")

TICKET_API_GET_URL = require_env("TICKET_API_GET_URL")

x_internal_secret = require_env("x-internal-secret")

# -----------------------------
# LEGACY TOKEN CACHE
# -----------------------------
# Bypassed: Static x-api-key is used directly instead of JWT tokens.
_access_token: Optional[str] = None
_login_lock = asyncio.Lock()

# -----------------------------
# NAME SANITIZER
# -----------------------------
def sanitize_name(value: str, fallback: str = "Solar Plant") -> str:
    """
    The ticket API's `name` field (validated via express-validator) only
    accepts letters and spaces. Strip digits/punctuation so plant names
    like "DUMPY EXPO 1.5 MWp solar plant-Vanakpur" don't get rejected.
    """
    cleaned = re.sub(r"[^A-Za-z\s]", " ", value or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or fallback

"""
async def login() -> str:
    payload = {
        "identifier": USER_API_IDENTIFIER,
        "password": USER_API_PASSWORD
    }

    logger.info("Authenticating with ticket API...")

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(USER_API_LOGIN_URL, json=payload)
    except httpx.RequestError as e:
        logger.error("Login request failed: %s", str(e))
        raise RuntimeError("Ticket API login request failed") from e

    if resp.status_code >= 400:
        logger.error("Login failed [%s]: %s", resp.status_code, resp.text)
        resp.raise_for_status()

    data = resp.json()
    token = None

    if isinstance(data, dict):
        token = (
            data.get("access_token")
            or data.get("token")
            or (data.get("data") or {}).get("token")
            or (data.get("result") or {}).get("token")
            or (data.get("data") or {}).get("access_token")
        )

    if not token:
        logger.error("Invalid login response: %s", data)
        raise ValueError("Token missing in login response")

    logger.info("Authentication successful")
    return token
"""

"""
async def get_token(force_refresh: bool = False) -> str:
    global _access_token

    async with _login_lock:
        if _access_token and not force_refresh:
            return _access_token

        _access_token = await login()
        return _access_token
"""

# -----------------------------
# CREATE TICKET
# -----------------------------
async def create_ticket(
    email: str,
    phone_number: str,
    plant_id: str,
    plant_name: str,
    title: str,
    description: str,
    attachment_ids: Optional[List[str]] = None,
    created_by: Optional[str] = None,
    user_full_name: Optional[str] = None,
) -> dict:
    import json

    payload = {
        "name": sanitize_name(user_full_name),
        "email": email,
        "phone_number": phone_number,
        "plant_id": str(plant_id),
        "title": title.strip(),
        "description": str(description).strip(),
        "status": "open",
        "priority": "high",
        "attachment_ids": None if not attachment_ids else attachment_ids,
        "source": "whatsapp",
        "created_by": str(created_by) if created_by else None
    }

    # -----------------------------
    # DEBUG LOGS
    # -----------------------------
    logger.info(
        "FINAL TICKET PAYLOAD:\n%s",
        json.dumps(payload, indent=2, default=str)
    )

    logger.info(
        "Ticket fields | name=%r email=%r phone=%r plant_id=%r title=%r created_by=%r",
        payload["name"],
        payload["email"],
        payload["phone_number"],
        payload["plant_id"],
        payload["title"],
        payload["created_by"]
    )

    headers = {
        "Content-Type": "application/json",
        "api-key": x_internal_secret
    }

    logger.info(
        "Creating ticket | plant=%s | plant_id=%s",
        plant_name,
        plant_id,
    )

    async with httpx.AsyncClient(timeout=20) as client:
        try:
            resp = await client.post(
                TICKET_API_URL,
                json=payload,
                headers=headers,
            )
        except httpx.RequestError as e:
            logger.exception("Ticket API request failed")
            raise 

        logger.info("TICKET API STATUS CODE: %s", resp.status_code)
        logger.info("TICKET API RAW RESPONSE: %s", resp.text)

        try:
            response_data = resp.json()
            logger.info(
                "TICKET API PARSED RESPONSE:\n%s",
                json.dumps(response_data, indent=2, default=str)
            )
        except Exception:
            logger.exception("Failed to parse API response")
            response_data = {"raw_response": resp.text}

        """
        if resp.status_code == 401:
            logger.warning("Token expired. Refreshing token...")
            _access_token = None
            # token = await get_token(force_refresh=True)
            # headers["Authorization"] = f"Bearer {token}"
            try:
                resp = await client.post(
                    TICKET_API_URL,
                    json=payload,
                    headers=headers,
                )
            except httpx.RequestError as e:
                logger.exception("Retry request failed")
                raise RuntimeError(
                    "Ticket API communication failure during retry"
                ) from e

            logger.info("RETRY STATUS CODE: %s", resp.status_code)
            logger.info("RETRY RAW RESPONSE: %s", resp.text)

            try:
                response_data = resp.json()
                logger.info(
                    "RETRY PARSED RESPONSE:\n%s",
                    json.dumps(response_data, indent=2, default=str)
                )
            except Exception:
                logger.exception("Failed to parse retry response")
                response_data = {"raw_response": resp.text}
        """

        # -----------------------------
        # ERROR HANDLING
        # -----------------------------
        if resp.status_code >= 400:
            logger.error(
                "Ticket creation failed [%s]: %s",
                resp.status_code,
                resp.text,
            )
            resp.raise_for_status()

        logger.info("Ticket created successfully")

        # --------------------------
        #  EXTRACT A TICKET NUMBER
        # --------------------------
        ticket_number = None

        def _dig(d: dict, *keys):
            """Try multiple key variants on a dict, return first truthy match."""
            if not isinstance(d, dict):
                return None
            for k in keys:
                val = d.get(k)
                if val:
                    return val
            return None

        if isinstance(response_data, dict):
            data_block = response_data.get("data") or {}
            ticket_block = data_block.get("ticket") or {}

            # 1. The real shape: data -> ticket -> ticket_number
            ticket_number = _dig(
                ticket_block,
                "ticket_number", "ticketNumber", "ticket_no", "ticketNo",
                "number", "id", "ticket_id", "ticketId",
            )

            # 2. Fallback: data -> ticket_number directly
            if not ticket_number:
                ticket_number = _dig(
                    data_block,
                    "ticket_number", "ticketNumber", "ticket_no", "ticketNo",
                    "number",
                )

            # 3. Fallback: top-level
            if not ticket_number:
                ticket_number = _dig(
                    response_data,
                    "ticket_number", "ticketNumber", "ticket_no", "ticketNo",
                    "number",
                )

            # 4. Fallback: response_data -> ticket directly (no "data" wrapper)
            if not ticket_number:
                ticket_number = _dig(
                    response_data.get("ticket") or {},
                    "ticket_number", "ticketNumber", "ticket_no", "ticketNo",
                    "number", "id",
                )

        if not ticket_number:
            logger.warning(
                "Could not extract ticket number after all fallbacks. Raw response_data=%s",
                response_data,
            )
        else:
            logger.info("Extracted Ticket Number: %s", ticket_number)

        return {
            "success": True,
            "message": "Ticket created successfully",
            "ticket_number": ticket_number,
            "data": response_data
        }


import json
import httpx

async def get_ticket(ticket_number: str):

    ticket_number = ticket_number.strip()

    headers = {
        "Content-Type": "application/json",
        "api-key": x_internal_secret
    }

    url = f"{TICKET_API_GET_URL.rstrip('/')}/{ticket_number}"

    # ─────────────────────────────
    # DEBUG: Request info
    # ─────────────────────────────
    logger.info("=" * 80)
    logger.info("ENTERED get_ticket()")
    logger.info("Ticket Number : %s", ticket_number)
    logger.info("URL           : %s", url)
    logger.info("Headers       : %s", headers)
    logger.info("=" * 80)

    async with httpx.AsyncClient(timeout=20) as client:
        try:
            response = await client.get(
                url,
                headers=headers
            )

        except httpx.ConnectError:
            logger.exception("CONNECT ERROR - Ticket API not reachable")
            raise

        except httpx.RequestError:
            logger.exception("REQUEST ERROR - Ticket API failed")
            raise

    # ─────────────────────────────
    # DEBUG: Raw response
    # ─────────────────────────────
    logger.info("=" * 80)
    logger.info("STATUS CODE : %s", response.status_code)
    logger.info("HEADERS     : %s", dict(response.headers))
    logger.info("RAW RESPONSE:")
    logger.info(response.text)
    logger.info("=" * 80)

    # ─────────────────────────────
    # Parse JSON safely
    # ─────────────────────────────
    try:
        response_data = response.json()

        logger.info("PARSED JSON RESPONSE:")
        logger.info(json.dumps(response_data, indent=4, default=str))

    except Exception:
        logger.exception("FAILED TO PARSE JSON RESPONSE")
        response_data = {}

    # ─────────────────────────────
    # Extract ticket
    # ─────────────────────────────
    ticket = None

    if isinstance(response_data, dict):
        outer_data = response_data.get("data") or {}

        ticket = (
            outer_data.get("data")     # actual shape: data -> data -> {fields}
            or outer_data.get("ticket")
            or response_data.get("ticket")
            or (outer_data if "ticket_number" in outer_data else None)
            or response_data
        )

        if not isinstance(ticket, dict):
            ticket = {}

    logger.info("=" * 80)
    logger.info("EXTRACTED TICKET:")
    logger.info(json.dumps(ticket, indent=4, default=str))
    logger.info("=" * 80)

    # ─────────────────────────────
    # Error handling
    # ─────────────────────────────
    if response.status_code >= 400:
        logger.error(
            "TICKET API FAILED [%s] %s",
            response.status_code,
            response.text
        )
        response.raise_for_status()

    return {
        "success": True,
        "message": "Ticket fetched successfully",
        "ticket": ticket,
        "data": response_data
    }