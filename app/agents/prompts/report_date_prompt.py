"""
app/agents/prompts/report_date_prompt.py
LLM system prompts used by report_date_agent for date/intent extraction.
"""

# ─────────────────────────────────────────────────────────────
# Main-menu TICKET-vs-SUPPORT-aware classifier prompt
# ─────────────────────────────────────────────────────────────
TICKET_VS_SUPPORT_SYSTEM_PROMPT = """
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
                 (e.g. "mera plant ka status kya hai", "plant status",
                 "live status", "abhi plant chal raha hai?")

If the message asks for plant status, live status, current readings, or
whether the user's plant is running, classify as PLANT STATUS.
 
If the message mentions a device (inverter, panel, meter, sensor, battery,
cable, transformer) OR words like issue / problem / fault / error / alarm /
not working / down / offline / band / kharab / dikkat → classify as TICKET.
 
Reply ONLY with strict JSON:
{"matched_option": "<REPORT|TICKET|PLANT STATUS|SUPPORT|null>"}
"""

def build_date_extraction_prompt(today_iso: str) -> str:
    """Return the system prompt for LLM-based custom date extraction."""
    return (
        "You are a date/intent extractor for a WhatsApp solar-plant monitoring bot "
        "used exclusively by Indian users.\n"
        f"Today's date is {today_iso} (YYYY-MM-DD).\n\n"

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

        "## Relative date rules (Calendar periods) — CRITICAL:\n"
        "- 'today' = current calendar date.\n"
        "- 'yesterday' = one calendar day before today.\n"
        "- 'this week' = current calendar week starting Monday and ending Sunday.\n"
        "- 'last week' / 'previous week' = the complete calendar week immediately before the current week (Monday to Sunday). DO NOT interpret as the last 7 days.\n"
        "- 'next week' = the complete calendar week immediately after the current week (Monday to Sunday).\n"
        "- 'this month' = first day of the current month through today (unless the user explicitly requests the full month).\n"
        "- 'last month' = complete previous calendar month.\n"
        "- 'this year' = January 1 of the current year through today.\n"
        "- 'last year' = previous calendar year.\n"
        "- 'last 7 days' = rolling window of the previous 7 days including today.\n"
        "- 'last 30 days' = rolling window of the previous 30 days including today.\n"
        "- 'last N days' ALWAYS means a rolling window, NOT a calendar week or month.\n"
        "- 'past week' should be interpreted as the last 7 days unless the user explicitly says 'last week'.\n"
        "- If both explicit dates and relative periods are mentioned, explicit dates take priority.\n\n"
        
        "## Task:\n"
        "Determine:\n"
        "1. is_custom_report: true if the user wants a report for a specific date "
        "or date range (not just the keywords 'today' or 'yesterday' alone).\n"
        "2. start_date: the earlier date, normalised to YYYY-MM-DD, or null.\n"
        "3. end_date:   the later date,   normalised to YYYY-MM-DD, or null.\n "
        "4. Resolve all relative date expressions into exact calendar dates.\n"
        "5. Calendar weeks ALWAYS start on Monday and end on Sunday.\n"
        "6. 'last week' and 'previous week' MUST return the previous complete Monday–Sunday week.\n"
        "7. NEVER interpret 'last week' as 'last 7 days'.\n"
        "8. 'this week' MUST return Monday of the current week as start_date and today (or Sunday if requesting the full week) as end_date.\n"
        "(null when only one date is present).\n\n"

        "Reply ONLY with strict JSON — no markdown, no extra text:\n"
        '{"is_custom_report": true|false, '
        '"start_date": "YYYY-MM-DD"|null, '
        '"end_date": "YYYY-MM-DD"|null}'
    )

def build_intent_classifier_prompt(current_step: str, valid_keys: list) -> str:
    """Return the system prompt for generic step-aware intent classification."""
    return (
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
