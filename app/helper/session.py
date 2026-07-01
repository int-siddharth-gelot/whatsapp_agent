"""
app/helper/session.py

In-process session store keyed by normalised phone number.

Session step values:
    "awaiting_menu_choice"       — user got welcome menu, waiting for keyword
    "awaiting_report_type"       — user sent REPORT, waiting for 1-5
    "awaiting_plant"             — multiple plants, waiting for selection
    "awaiting_custom_date"       — combined single-message custom date/range
    "awaiting_custom_start_date" — fallback: waiting for start date only
    "awaiting_custom_end_date"   — fallback: waiting for end date only
    "awaiting_support_choice"    — user got support menu, waiting for 1 or 2
    "awaiting_ticket_submenu"    — user got ticket menu, waiting for 1 or 2
    "awaiting_ticket_number"     — waiting for ticket number to check status
    "awaiting_ticket_plant"      — multiple plants, waiting for ticket plant selection
    "awaiting_ticket_title"      — waiting for ticket title
    "awaiting_ticket_description"— waiting for ticket description
    "awaiting_ticket_image"      — waiting for image or skip
"""

import time as _time

_SESSION: dict[str, dict] = {}
_TTL_SEC = 600  # 10-minute idle timeout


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
    ctx["expires_at"] = _time.time() + _TTL_SEC
    return ctx


def session_clear(phone: str) -> None:
    """Delete the session for *phone*."""
    _SESSION.pop(phone, None)
