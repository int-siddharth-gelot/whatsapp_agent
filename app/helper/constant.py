import re

# ======================================================
# MESSAGE TEMPLATES  (static fallbacks — LLM humanises these at runtime)
# ======================================================
MSG = {

    # --- Entry point -------------------------------------------------
    "welcome": (
        "*IntelliSolar Monitoring*\n"
        "Hi! 👋 What would you like to do today?\n\n"
        " *Report* – generation & performance data\n"
        " *Ticket* – log a fault or issue\n"
        " *Status* – live plant readings\n"
        " *Support* – contact our team\n\n"
        "Reply with a keyword to continue."
    ),

    # --- Report flow -------------------------------------------------
    "report_menu": (
        "📊 *Generation Report*\n\n"
        "Select a period:\n\n"
        "*1* – Today\n"
        "*2* – Yesterday\n"
        "*3* – Last 7 days\n"
        "*4* – Last 30 days\n"
        "*5* – Custom range\n\n"
        "Reply with *1–5*."
    ),

    # One-shot combined custom date/range prompt (step: awaiting_custom_date)
    "custom_report_prompt": (
        "📅 *Custom Report*\n\n"
        "Send a date or date range:\n\n"
        "Single day → *15-06-2026*\n"
        "Range → *01-06-2026 to 15-06-2026*"
    ),

    # Kept for backward compatibility — identical prompt, separate key
    "custom_report_start_date": (
        "📅 *Custom Report*\n\n"
        "Send a date or date range:\n\n"
        "Single day → *15-06-2026*\n"
        "Range → *01-06-2026 to 15-06-2026*"
    ),

    # Fallback two-step flow: ask for end date after start date accepted
    "custom_report_end_date": (
        "📅 Enter the *end date* (DD-MM-YYYY).\n"
        "Example: *15-06-2026*"
    ),

    # Acknowledgement while report is being generated
    "report_requested": (
        "⏳ Your report is being generated and will be shared here shortly."
    ),

    # Confirmation after report PDF is sent
    "report_sent": "✅ *Report ready.* Sent above.",

    # --- Date validation ---------------------------------------------
    # Use .format(raw=<user_input>) when sending
    "invalid_date_format": (
        "❌ *{raw}* isn't a valid date.\n"
        "Use *DD-MM-YYYY*, e.g. *15-06-2026*."
    ),

    # Plain version when no raw input echo is needed
    "invalid_date_format_plain": (
        "❌ Invalid date. Use *DD-MM-YYYY*, e.g. *15-06-2026*."
    ),

    "future_date_not_allowed": (
        "❌ Future dates aren't allowed. Pick a date up to today."
    ),

    "invalid_date_range": (
        "❌ End date must be after the start date."
    ),

    # --- Ticket flow -------------------------------------------------
    "ticket_menu": (
        "🎫 *Tickets*\n\n"
        "*1* – Create a new ticket\n"
        "*2* – Check ticket status\n\n"
        "Reply with *1* or *2*."
    ),

    # NEW: prompt shown when user chooses "Check ticket status" but
    # hasn't included a ticket number yet
    "ticket_number_prompt": (
        "🔎 Please send your ticket number.\n"
        "Example: *TKT-1234*"
    ),

    # NEW: shown when the text sent in response to ticket_number_prompt
    # doesn't match the expected TICKET-#### format
    "ticket_number_invalid": (
        "❌ That doesn't look like a valid ticket number.\n"
        "Format: *TKT-1234*"
    ),

    "ticket_start": (
        "🎫 *New Ticket*\n\n"
        "Let's log your issue step by step.\n\n"
        "First, give it a short *title*.\n"
        "Example: _Inverter offline since morning_"
    ),

    "ticket_title_prompt": (
        "🎫 *Ticket Title*\n\n"
        "Give your issue a short title (max 80 characters).\n"
        "Example: _Inverter offline since morning_"
    ),

    "ticket_description_prompt": (
        "📝 *Describe the issue*\n\n"
        "Provide more detail — what happened, when, and any error codes you see."
    ),

    "ticket_image_prompt": (
        "📎 *Attach an image* _(optional)_\n\n"
        "Send a photo of the fault, error screen, or meter reading.\n"
        "Reply *Skip* to create the ticket without an image."
    ),

    "ticket_invalid_title": (
        "❌ Title is too short. Please enter at least 5 characters."
    ),

    "ticket_invalid_description": (
        "❌ Description is too short. Please give a bit more detail (at least 10 characters)."
    ),

    "ticket_created": (
         "✅ *Ticket logged.* Ticket Number: *{ticket_number}*\n"
         "Our team will follow up shortly."
    ),
    "ticket_created_no_number": (
        "✅ *Ticket logged.* Our team will follow up shortly."
    ),

    # --- Plant status ------------------------------------------------
    "plant_status_requested": (
        "⚡ Fetching live readings from your plant..."
    ),

    # --- Support flow ------------------------------------------------
    "support": (
        "📞 *Support*\n\n"
        "*1* – Email support\n"
        "*2* – Request a callback\n"
        "*3* – Escalate an urgent issue"
    ),

    "support_email": (
        "📧 Email us at *support@intellisolar.ai*\n"
        "Typical response time: 24 hours."
    ),

    "support_callback": (
        "📞 *Callback requested.* We'll call you shortly."
    ),

    "support_escalation": (
        "🚨 *Escalated.* Your issue has been flagged as priority."
    ),

    # --- Session / errors --------------------------------------------
    "session_expired": (
        "⌛ Session timed out. Here's the main menu:\n"
        "Say Hello to Start Again..!!"
    ),

    "invalid_choice": (
        "❓ Didn't catch that.\n"
        "Reply with: *Report* | *Ticket* | *Status* | *Support*"
    ),

    "error_fallback": (
        "⚠️ Something went wrong. Please try again in a moment."
    ),

    # --- Account -----------------------------------------------------
    "no_plants": (
        "🌱 No plants linked to your account yet.\n"
        "Contact *support@intellisolar.ai* to get set up."
    ),
}

# ======================================================
# TICKET NUMBER PATTERN
# ======================================================
# Matches ticket numbers like TICKET-1234 (case-insensitive), whether
# standalone or embedded in free text such as
# "what is my ticket status for TICKET-1234".
#
# Used by whatsapp_webhook.py to detect a ticket number anywhere in an
# inbound message (regardless of session step), and by
# ticket_handler.handle_ticket_number_input() to validate input collected
# specifically via the "Check ticket status" sub-menu flow.
TICKET_NUMBER_REGEX = re.compile(r"\bTKT-\d{2,8}\b", re.IGNORECASE)

# ======================================================
# SITUATION → MSG KEY MAPPING
# ======================================================
# Maps every HumanSituation value to the MSG key that carries its
# static fallback text.  human_responder imports this so the fallback
# dict and the MSG dict are never out of sync.
#
# Import pattern in human_responder.py:
#
#   from app.helper.constant import MSG, SITUATION_MSG_KEY
#   from app.helper.constant import HumanSituation          # re-exported below
#
# Then build _STATIC_FALLBACKS dynamically:
#   _STATIC_FALLBACKS = {
#       sit: MSG[key] for sit, key in SITUATION_MSG_KEY.items()
#   }

SITUATION_MSG_KEY: dict[str, str] = {
    # HumanSituation value        : MSG key
    "invalid_choice":               "invalid_choice",
    "invalid_date":                 "invalid_date_format_plain",
    "future_date":                  "future_date_not_allowed",
    "invalid_date_range":           "invalid_date_range",
    "session_expired":              "session_expired",
    "no_plants":                    "no_plants",
    "error_fallback":               "error_fallback",
    "unrecognized_input":           "invalid_choice",
    "report_requested":             "report_requested",
    "custom_prompt":                "custom_report_prompt",
    "ticket_title_prompt":        "ticket_title_prompt",
    "ticket_description_prompt":  "ticket_description_prompt",
    "ticket_image_prompt":        "ticket_image_prompt",
    "ticket_invalid_title":       "ticket_invalid_title",
    "ticket_invalid_description": "ticket_invalid_description",
}

# ======================================================
# KEYWORD MAPS
# ======================================================
# Free-text inputs that reset the conversation and route
# the user back to the main menu.
GREETING_KEYWORDS = {
    # English greetings
    "HI", "HELLO", "HEY", "HEYA", "HIYA", "YO",
    "HII", "HIII", "HELLOO", "HELLOOO", "HEYY", "HEYYY",
    "HI THERE", "HELLO THERE", "HEY THERE",
    "SUP", "WASSUP", "WHATSUP",

    # Time-based greetings
    "GOOD MORNING", "GOOD AFTERNOON", "GOOD EVENING",
    "GOOD NIGHT", "GOOD DAY",

    # Navigation / control commands
    "START", "BEGIN", "MENU", "HOME", "HELP",
    "RESTART", "RESET", "BACK", "MAIN", "MAIN MENU",

    # Confirmations
    "OK", "OKAY", "YES", "YEAH", "YEP", "YA", "SURE",

    # Hindi
    "NAMASTE", "NAMASKAR", "NAMASKAAR", "NAMSTE", "PRANAM", "PRANAAM",
    "KAISE HO", "KYA HAL",

    # Gujarati
    "KEM CHO", "KEM CHE", "JAI SHREE KRISHNA", "JAY SHREE KRISHNA",
}
