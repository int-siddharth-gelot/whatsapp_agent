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
USER_API_LOGIN_URL = require_env("TICKET_API_LOGIN_URL")
TICKET_API_URL = require_env("TICKET_API_CREATE_URL")

USER_API_IDENTIFIER = require_env("TICKET_API_IDENTIFIER")
USER_API_PASSWORD = require_env("TICKET_API_PASSWORD")

x_internal_secret = require_env("x-internal-secret")


# -----------------------------
# TOKEN CACHE
# -----------------------------
_access_token: Optional[str] = None
_login_lock = asyncio.Lock()


# -----------------------------
# NAME SANITIZER (NEW)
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

# -----------------------------
# LOGIN FUNCTION
# -----------------------------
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

# -----------------------------
# GET TOKEN
# -----------------------------
async def get_token(force_refresh: bool = False) -> str:
    global _access_token

    async with _login_lock:
        if _access_token and not force_refresh:
            return _access_token

        _access_token = await login()
        return _access_token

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
    created_by:Optional[str] = None,
    user_full_name: Optional[str] = None,
) -> dict:
    """
    Create ticket in external system.
    Auto refresh token on 401.
    """
    import json

    global _access_token

    payload = {
        "name": sanitize_name(user_full_name),  # temporary test
        "email": email,
        "phone_number": phone_number,
        "plant_id": str(plant_id),
        "title": title.strip(),
        "description": str(description).strip(),
        "status": "open",
        "priority": "high",
        "attachment_ids": None if not attachment_ids else attachment_ids,
        "source":"Whatsapp",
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
        "Ticket fields | name=%r email=%r phone=%r plant_id=%r title=%r",
        payload["name"],
        payload["email"],
        payload["phone_number"],
        payload["plant_id"],
        payload["title"],
    )

    token = await get_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "x-internet-secret":x_internal_secret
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

        # -----------------------------
        # TOKEN REFRESH
        # -----------------------------
        if resp.status_code == 401:
            logger.warning("Token expired. Refreshing token...")
            _access_token = None
            token = await get_token(force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"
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