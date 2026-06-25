import logging
import re
from datetime import date, datetime
from typing import Optional
from rapidfuzz import fuzz, process
from app.services.llm_service import get_llm_response, parse_json_response
from app.helper.constant import GREETING_KEYWORDS

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
# Constants & thresholds
# ─────────────────────────────────────────────────────────────

FUZZY_GREETING_THRESHOLD = 80
FUZZY_OPTION_THRESHOLD   = 75

# Dates more than this many years in the past are almost certainly a
# format-parsing error (e.g. MM-DD instead of DD-MM).
MAX_PAST_YEARS = 5

# Maximum date range a user can request in one report (guard against
# accidental huge ranges that would hammer the DB).
MAX_RANGE_DAYS = 366

# ─────────────────────────────────────────────────────────────
# Option dictionaries
# ─────────────────────────────────────────────────────────────

# In MENU_CHOICE_OPTIONS
MENU_CHOICE_OPTIONS: dict[str, str] = {
    "REPORT":       "REPORT",
    "TICKET":       "TICKET",
    "PLANT STATUS": "PLANT STATUS",
    "SUPPORT":      "SUPPORT",
    "MY ACCOUNT":   "MY ACCOUNT",      # ← add
    "MY PLANTS":    "MY ACCOUNT",      # ← alias
}

# In REPORT_TYPE_OPTIONS — no change needed
REPORT_TYPE_OPTIONS: dict[str, str] = {
    "1":                    "1",
    "2":                    "2",
    "3":                    "3",
    "4":                    "4",
    "5":                    "5",
    "TODAY REPORT":         "1",
    "TODAY":                "1",
    "YESTERDAY REPORT":     "2",
    "YESTERDAY":            "2",
    "LAST 7 DAYS REPORT":   "3",
    "LAST 7 DAYS":          "3",
    "WEEKLY REPORT":        "3",
    "LAST 1 MONTH REPORT":  "4",
    "LAST MONTH":           "4",
    "MONTHLY REPORT":       "4",
    "CUSTOM REPORT":        "5",
    "CUSTOM":               "5",
}

# keyword dictionaries - TICKET vs SUPPORT pre-classifier
TICKET_KEYWORDS: list[str] = [
    # device
    "inverter","panel","solar panel","meter","sensor","battery"
    "transformer","cable","wire","junction box","combiner",
    "string","module","tracker","actuator","plant"
    #problem words
    "issue","problem","fault","error","alarm","alert",
    "not working","not generating","down","offline","failed",
    "failure","broken","damaged","tripped","overheating",
    "low generation","zero generation","data missing",
    "communication error","no data"
    ## Hindi/Gujarati
    "kharab","band","theek nahi","nahi chal raha",
    "samasya","dikkat","problem hai"
]

SUPPORT_KEYWORDS: list[str] = [
    # account & access
    "login","password","otp","access","account","register",
    "username","credentials","forgot","reset","blocked","locked",
    ## billing & commercial issue
    "billing","invoice","payment","subscriptions","plan","renew",
    "charge","refund","pricing",
    #app / portal
    "app","portal","website","dashboard","not loading",
    "slow","update","notification","settings"
    ## general help
    "help","how to","guide","tutorial","explain"
    ## hindi
    "madad","samajh nahi","kaise kare"
]

def _keyword_classify(message: str) -> Optional[str]:
    """
    scan the message for Ticket vs Support keywords.

    Return "TICKET","SUPPORT", OR None(no strong signal found).
    Priority: if BOTH match (e.g. "inverter login issue"),
    TICKET wins — a device problem is always more actionable.
    """
    msg_lower = message.lower()

    ticket_hit = any(kw in msg_lower for kw in TICKET_KEYWORDS)
    suport_hit = any(kw in msg_lower for kw in SUPPORT_KEYWORDS)

    if ticket_hit:
        matched = [kw in msg_lower for kw in TICKET_KEYWORDS]
        logger.info("_Keyword_classify: Ticket via keywords %s",matched)
        return "TICKET"
    
    if suport_hit:
        matched = [kw for kw in SUPPORT_KEYWORDS if kw in msg_lower]
        logger.info("_keyword_classify: Supoort via keyword %s",matched)
        return "SUPPORT"
    
    return None

# ─────────────────────────────────────────────────────────────
# Greeting / restart detection
# ─────────────────────────────────────────────────────────────
def is_greeting(message: str, threshold: int = FUZZY_GREETING_THRESHOLD) -> bool:
    """
    Returns True if *message* looks like a greeting / session-restart
    keyword (exact or fuzzy match against GREETING_KEYWORDS).
    """
    msg = message.strip().upper()
    if not msg:
        return False
    if msg in GREETING_KEYWORDS:
        return True
    match = process.extractOne(msg, GREETING_KEYWORDS, scorer=fuzz.ratio)
    if match is None:
        return False
    _, score, _ = match
    return score >= threshold

# ─────────────────────────────────────────────────────────────
# Low-level date parsing  (regex-based, no LLM)
# ─────────────────────────────────────────────────────────────

# Accepted formats: DD-MM-YYYY, DD/MM/YYYY, YYYY-MM-DD
# The first two are Indian-standard; the third is ISO.
_DATE_FORMATS = [
    ("%d-%m-%Y", re.compile(r"^\d{1,2}-\d{1,2}-\d{4}$")),
    ("%d/%m/%Y", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")),
    ("%Y-%m-%d", re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")),
]

# Range separators between two date tokens
_RANGE_SEPARATOR = re.compile(
    r"\s*(?:to|TO|→|-|–|—|se|SE)\s*",
    re.IGNORECASE,
)

# Captures two date-like tokens around a separator
_RANGE_RE = re.compile(
    r"(\d{1,4}[/\-]\d{1,2}[/\-]\d{2,4})"                  # start
    r"(?:\s+(?:to|TO|se)\s+|\s*(?:→|–|—)\s+|\s+-\s+)"     # separator
    r"(\d{1,4}[/\-]\d{1,2}[/\-]\d{2,4})",                 # end
    re.IGNORECASE,
)

# Captures a lone date token anywhere in a sentence
_SINGLE_DATE_RE = re.compile(
    r"(\d{1,4}[/\-]\d{1,2}[/\-]\d{2,4})"
)

def _try_parse_date_token(token: str) -> Optional[date]:
    """
    Parse a single date string token.  Tries DD-MM-YYYY and DD/MM/YYYY
    before ISO YYYY-MM-DD so Indian dates are always preferred.

    Returns a date object or None.
    """
    token = token.strip()
    for fmt, pattern in _DATE_FORMATS:
        if pattern.match(token):
            try:
                return datetime.strptime(token, fmt).date()
            except ValueError:
                continue
    # Last resort: try all formats without the regex pre-filter
    for fmt, _ in _DATE_FORMATS:
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    return None

def _is_plausible_date(d: date, today: date) -> bool:
    """
    Sanity-check a parsed date:
      - Not more than MAX_PAST_YEARS in the past (catches MM/DD swap)
      - Not in the future
    """
    earliest = today.replace(year=today.year - MAX_PAST_YEARS)
    return earliest <= d <= today

def _regex_extract_range(message: str, today: date) -> Optional[tuple[date, date]]:
    """
    Try to extract a date range purely with regex (no LLM).
    Returns (start_date, end_date) if both parse and are plausible,
    otherwise None.
    """
    m = _RANGE_RE.search(message)
    if not m:
        return None

    start = _try_parse_date_token(m.group(1))
    end   = _try_parse_date_token(m.group(2))

    if not start or not end:
        logger.warning(
            "_regex_extract_range: failed to parse tokens %r / %r",
            m.group(1), m.group(2),
        )
        return None

    if not _is_plausible_date(start, today):
        logger.warning(
            "_regex_extract_range: start date %s failed plausibility check "
            "(today=%s, MAX_PAST_YEARS=%d). Possible MM/DD swap.",
            start, today, MAX_PAST_YEARS,
        )
        return None
    
    if not _is_plausible_date(end, today):
        logger.warning(
            "_regex_extract_range: end date %s failed plausibility check.",
            end,
        )
        return None
    return start, end

def _regex_extract_single(message: str, today: date) -> Optional[date]:
    """
    Try to extract a single date purely with regex (no LLM).
    Returns a date if it parses and is plausible, otherwise None.
    """
    m = _SINGLE_DATE_RE.search(message)
    if not m:
        return None

    d = _try_parse_date_token(m.group(1))
    if not d:
        return None

    if not _is_plausible_date(d, today):
        logger.warning(
            "_regex_extract_single: date %s failed plausibility (today=%s).",
            d, today,
        )
        return None
    return d

# ─────────────────────────────────────────────────────────────
# Fuzzy intent matcher
# ─────────────────────────────────────────────────────────────
def fuzzy_match_option(
    message: str,
    options: dict[str, str],
    threshold: int = FUZZY_OPTION_THRESHOLD,
) -> Optional[str]:
    """
    Returns the resolved value from *options* or None.
    Tries exact key lookup first, then rapidfuzz similarity.
    """
    msg = message.strip().upper()
    if not msg:
        return None

    if msg in options:
        return options[msg]

    match = process.extractOne(msg, options.keys(), scorer=fuzz.ratio)
    if match is None:
        return None

    best_key, score, _ = match
    if score >= threshold:
        logger.info(
            "fuzzy_match_option: %r -> %r (score=%s)", message, best_key, score
        )
        return options[best_key]
    return None

# ─────────────────────────────────────────────────────────────
# LLM intent classifier
# ─────────────────────────────────────────────────────────────
async def llm_resolve_option(
    message: str,
    current_step: str,
    options: dict[str, str],
) -> Optional[str]:
    """
    Calls the LLM to classify *message* into one of *options*.
    Returns the resolved value or None on failure / no match.
    """
    valid_keys = sorted(set(options.keys()))

    system_prompt = (
        "You are an intent classifier for a WhatsApp solar-plant monitoring bot.\n"
        f"The user is currently at step: \"{current_step}\".\n"
        f"Valid options the user can choose from: {valid_keys}.\n\n"
        "The message may contain typos, be in Hindi/Gujarati/English, "
        "or be a natural-language sentence (e.g. \"show me yesterday's data\").\n\n"
        "Map the message to the SINGLE closest valid option from the list above.\n"
        "If nothing matches, return null.\n"
        "Reply ONLY with strict JSON — no markdown, no extra text:\n"
        '{"matched_option": "<one of the valid options exactly as written, or null>"}'
    )

    try:
        raw    = await get_llm_response(message, system_prompt, max_tokens=100)
        result = parse_json_response(raw)
    except Exception:
        logger.exception("llm_resolve_option: LLM call failed for %r", message)
        return None

    if not isinstance(result, dict):
        logger.warning("llm_resolve_option: unexpected response type %r", result)
        return None

    matched = result.get("matched_option")
    if matched in options:
        logger.info("llm_resolve_option: %r -> %r", message, matched)
        return options[matched]

    logger.info(
        "llm_resolve_option: no confident match for %r (got %r)", message, matched
    )
    return None

# ─────────────────────────────────────────────────────────────
# LLM intent classifier  —  main menu (TICKET vs SUPPORT aware)
# ─────────────────────────────────────────────────────────────

_TICKET_VS_SUPPORT_SYSTEM_PROMPT = """
You are an intent classifier for a WhatsApp solar-plant monitoring bot.
 
The user is at the main menu and typed a free-text message.
Classify it into EXACTLY ONE of: REPORT, TICKET, PLANT STATUS, SUPPORT.
 
Definitions — follow these strictly:
  TICKET       = any hardware/device/plant problem the user is reporting
                 (inverter issue, panel fault, no generation, alarm, data
                 missing, offline, tripped, overheating, communication error)
  SUPPORT      = account/app/billing/login help that is NOT a device problem
                 (password reset, billing query, app not loading, how-to guide)
  REPORT       = user wants a generation or performance report
  PLANT STATUS = user wants to know if their plant is running right now
 
If the message mentions a device (inverter, panel, meter, sensor, battery,
cable, transformer) OR words like issue / problem / fault / error / alarm /
not working / down / offline / band / kharab / dikkat → classify as TICKET.
 
Reply ONLY with strict JSON:
{"matched_option": "<REPORT|TICKET|PLANT STATUS|SUPPORT|null>"}
"""
 
async def _llm_classify_menu(message: str) -> Optional[str]:
    """
    LLM fallback specifically for the main-menu step.
    Uses a TICKET-vs-SUPPORT-aware system prompt so device problems
    never get misrouted to SUPPORT.
    Returns resolved value or None.
    """
    try:
        raw    = await get_llm_response(
            message, _TICKET_VS_SUPPORT_SYSTEM_PROMPT, max_tokens=60
        )
        result = parse_json_response(raw)
    except Exception:
        logger.exception("_llm_classify_menu: LLM call failed for %r", message)
        return None
 
    if not isinstance(result, dict):
        return None
 
    matched = result.get("matched_option")
    if matched in MENU_CHOICE_OPTIONS:
        logger.info("_llm_classify_menu: %r -> %r", message, matched)
        return MENU_CHOICE_OPTIONS[matched]
    return None
 
# ─────────────────────────────────────────────────────────────
# Combined intent resolver  (keyword → fuzzy → LLM)
# ─────────────────────────────────────────────────────────────
async def resolve_intent(
    message: str,
    current_step: str,
    options: dict[str, str],
    use_llm_fallback: bool = True,
) -> Optional[str]:
    """
    Returns the resolved token (e.g. "REPORT", "TICKET", or "3"),
    or None if no match — caller should send MSG["invalid_choice"].
 
    Resolution order
    ----------------
    1. Keyword pre-classifier  (main menu only, instant)
       → "inverter issue"  →  TICKET   (before fuzzy can misroute it)
       → "password reset"  →  SUPPORT
       → TICKET wins if both keyword sets match
 
    2. Exact / fuzzy match     (rapidfuzz, instant)
       → "REPROT"  →  REPORT
       → "TICKEET" →  TICKET
 
    3. LLM fallback            (Groq, only if 1 & 2 fail)
       → main menu  : uses TICKET-vs-SUPPORT-aware prompt
       → other steps: uses generic step-aware prompt
    """
    # ── 1. Keyword pre-classifier (main menu only) ────────────
    is_main_menu = set(options.keys()) >= {"REPORT", "TICKET", "SUPPORT"}
    if is_main_menu:
        keyword_result = _keyword_classify(message)
        if keyword_result and keyword_result in options.values():
            logger.info(
                "resolve_intent: keyword pre-classifier -> %r for %r",
                keyword_result, message,
            )
            return keyword_result
    
    # ── 2. Exact / fuzzy match ────────────────────────────────
    resolved = fuzzy_match_option(message, options)
    if resolved is not None:
        return resolved
    
    # ── 3. LLM fallback ──────────────────────────────────────
    if not use_llm_fallback:
        return None
 
    if is_main_menu:
        return await _llm_classify_menu(message)
 
    return await llm_resolve_option(message, current_step, options)

# ─────────────────────────────────────────────────────────────
# Custom date-range extraction  (regex-first, LLM fallback)
# ─────────────────────────────────────────────────────────────
async def extract_custom_report_request(
    message: str,
    today: date,
) -> Optional[dict]:
    """
    Extracts a custom date or date range from a free-text message.

    Strategy (in order):
      1. Regex range  — "2-6-2026 to 12-6-2026", "01/06/2026 se 10/06/2026"
      2. Regex single — "report for 5-6-2026"
      3. LLM fallback — natural language, mixed scripts, ambiguous formats

    After extraction (any path), dates are sanity-checked:
      - Both dates must not be in the future
      - start_date must be <= end_date
      - Range must not exceed MAX_RANGE_DAYS
      - Dates must pass the plausibility window (catches MM/DD swap)

    Returns:
        {
            "is_custom_report": bool,
            "start_date":       "YYYY-MM-DD" | None,
            "end_date":         "YYYY-MM-DD" | None,
            "source":           "regex_range" | "regex_single" | "llm" | "none"
        }
    or None if an unrecoverable error occurs.
    """
    msg = message.strip()
    if not msg:
        return {"is_custom_report": False, "start_date": None, "end_date": None, "source": "none"}
    
    # ── 1. Regex: date range ─────────────────────────────────
    regex_range = _regex_extract_range(msg, today)
    if regex_range:
        start_date, end_date = regex_range
        validated = _validate_date_pair(start_date, end_date, today, source="regex_range")
        if validated:
            return validated

    # ── 2. Regex: single date ────────────────────────────────
    regex_single = _regex_extract_single(msg, today)
    if regex_single:
        logger.info(
            "extract_custom_report_request: regex_single matched %s in %r",
            regex_single, msg,
        )
        return {
            "is_custom_report": True,
            "start_date":       regex_single.isoformat(),
            "end_date":         None,
            "source":           "regex_single",
        }
    
    # ── 3. LLM fallback ──────────────────────────────────────
    logger.info(
        "extract_custom_report_request: regex found nothing in %r — calling LLM", msg
    )
    llm_result = await _llm_extract_dates(msg, today)
    if llm_result is None:
        # LLM hard failure — return a safe non-match rather than crashing
        logger.error(
            "extract_custom_report_request: LLM failed for %r — returning non-match",
            msg,
        )
        return {"is_custom_report": False, "start_date": None, "end_date": None, "source": "none"}

    # Validate what the LLM returned
    is_custom = llm_result.get("is_custom_report", False)
    if not is_custom:
        return {"is_custom_report": False, "start_date": None, "end_date": None, "source": "llm"}

    start_raw = llm_result.get("start_date")
    end_raw   = llm_result.get("end_date")

    start_date = _safe_parse_iso(start_raw)
    end_date   = _safe_parse_iso(end_raw)

    # Plausibility check on LLM-returned dates (catches MM/DD swap by LLM)
    if start_date and not _is_plausible_date(start_date, today):
        logger.warning(
            "extract_custom_report_request: LLM start_date %s failed plausibility "
            "(today=%s). Possible MM/DD swap by LLM. Discarding.",
            start_date, today,
        )
        start_date = None

    if end_date and not _is_plausible_date(end_date, today):
        logger.warning(
            "extract_custom_report_request: LLM end_date %s failed plausibility. "
            "Discarding.",
            end_date,
        )
        end_date = None

    if start_date and end_date:
        validated = _validate_date_pair(start_date, end_date, today, source="llm")
        if validated:
            return validated
        # Validation failed (e.g. end < start) — still return start only
        logger.warning(
            "extract_custom_report_request: LLM pair failed validation "
            "(%s – %s) — falling back to start only", start_date, end_date,
        )
        return {
            "is_custom_report": True,
            "start_date":       start_date.isoformat(),
            "end_date":         None,
            "source":           "llm",
        }

    if start_date:
        return {
            "is_custom_report": True,
            "start_date":       start_date.isoformat(),
            "end_date":         None,
            "source":           "llm",
        }

    # LLM said is_custom_report=True but gave no usable date
    logger.warning(
        "extract_custom_report_request: LLM returned is_custom_report=True "
        "but no parseable dates for %r", msg,
    )
    return {"is_custom_report": False, "start_date": None, "end_date": None, "source": "llm"}

# ─────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────
def _safe_parse_iso(raw: Optional[str]) -> Optional[date]:
    """Parse an ISO date string (YYYY-MM-DD) safely. Returns None on failure."""
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except (ValueError, TypeError):
        logger.warning("_safe_parse_iso: could not parse %r", raw)
        return None

def _validate_date_pair(
    start_date: date,
    end_date: date,
    today: date,
    source: str,
) -> Optional[dict]:
    """
    Validate a (start, end) pair and return the canonical dict on success,
    or None if validation fails (caller decides what to do).
    """
    if end_date < start_date:
        logger.warning(
            "_validate_date_pair [%s]: end %s < start %s — swapping",
            source, end_date, start_date,
        )
        # Swap rather than reject — user likely entered them in wrong order
        start_date, end_date = end_date, start_date

    span = (end_date - start_date).days
    if span > MAX_RANGE_DAYS:
        logger.warning(
            "_validate_date_pair [%s]: range %d days exceeds MAX_RANGE_DAYS=%d",
            source, span, MAX_RANGE_DAYS,
        )
        return None

    logger.info(
        "_validate_date_pair [%s]: valid range %s – %s (%d days)",
        source, start_date, end_date, span,
    )
    return {
        "is_custom_report": True,
        "start_date":       start_date.isoformat(),
        "end_date":         end_date.isoformat(),
        "source":           source,
    }

async def _llm_extract_dates(message: str, today: date) -> Optional[dict]:
    """
    Call the LLM to extract date intent from a natural-language message.
    Returns the raw parsed dict or None on hard failure.

    The prompt is written to be maximally unambiguous about DD-MM-YYYY
    with concrete examples so the LLM cannot default to MM-DD-YYYY.
    """
    system_prompt = (
        "You are a date/intent extractor for a WhatsApp solar-plant monitoring bot "
        "used exclusively by Indian users.\n"
        f"Today's date is {today.isoformat()} (YYYY-MM-DD).\n\n"

        "## Date format rules — CRITICAL, follow exactly:\n"
        "- ALL ambiguous numeric dates use DD-MM-YYYY (day first). This is "
        "non-negotiable.\n"
        "- '2-6-2026'  means 2nd June 2026  → 2026-06-02   (NOT 6th February)\n"
        "- '12-6-2026' means 12th June 2026  → 2026-06-12   (NOT 6th December)\n"
        "- '1-12-2025' means 1st December 2025 → 2025-12-01\n"
        "- '2026-06-02' is already ISO and stays as-is.\n"
        "- If the month value would be > 12 after DD-MM-YYYY parsing, then the "
        "token is unambiguously DD-MM-YYYY — parse accordingly.\n\n"

        "## Language notes:\n"
        "- Message may be in English, Hindi, or Gujarati (often transliterated).\n"
        "- 'se' / 'से' / 'थी' / 'to' / 'tak' between two dates = date range.\n"
        "- 'muje', 'mujhe', 'mera', 'report do', 'bhejo' = 'give me a report'.\n\n"

        "## Task:\n"
        "Determine:\n"
        "1. is_custom_report: true if the user wants a report for a specific date "
        "or date range (not just the keywords 'today' or 'yesterday' alone).\n"
        "2. start_date: the earlier date, normalised to YYYY-MM-DD, or null.\n"
        "3. end_date:   the later date,   normalised to YYYY-MM-DD, or null "
        "(null when only one date is present).\n\n"

        "Reply ONLY with strict JSON — no markdown, no extra text:\n"
        '{"is_custom_report": true|false, '
        '"start_date": "YYYY-MM-DD"|null, '
        '"end_date": "YYYY-MM-DD"|null}'
    )

    try:
        raw    = await get_llm_response(message, system_prompt, max_tokens=150)
        result = parse_json_response(raw)
    except Exception:
        logger.exception("_llm_extract_dates: LLM call failed for %r", message)
        return None
    
    if not isinstance(result, dict) or "is_custom_report" not in result:
        logger.warning("_llm_extract_dates: unexpected response shape: %r", result)
        return None
    
    logger.info("_llm_extract_dates: %r -> %r", message, result)
    return result