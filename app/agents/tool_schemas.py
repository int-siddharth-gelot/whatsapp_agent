"""
app/agents/tool_schemas.py
Groq-compatible tool definitions for every agent capability.
Each entry follows the exact shape Groq expects:
    {
        "type": "function",
        "function": {
            "name":        "<unique snake_case name>",
            "description": "<what this tool does — LLM reads this>",
            "parameters":  { <JSON Schema object> }
        }
    }
The orchestrator imports ORCHESTRATOR_TOOLS (the full list) and passes
it to get_tool_call_response().  The executor imports the individual
schemas only when it needs to validate arguments.
"""

# ─────────────────────────────────────────────────────────────
# Tool 1 — FAQ / knowledge-base lookup (faq_agent)
# ─────────────────────────────────────────────────────────────
TOOL_ANSWER_FAQ = {
    "type": "function",
    "function": {
        "name": "answer_faq",
        "description": (
            "Search the solar-plant knowledge base and return a precise answer "
            "to the user's question. Use this when the user is asking a general "
            "question about the system, product, warranty, installation, or any "
            "topic that can be answered from uploaded documents. "
            "Do NOT use for report requests or ticket logging."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "The user's question exactly as they typed it, "
                        "or a clean rephrasing that preserves the original intent."
                    ),
                }
            },
            "required": ["query"],
        },
    },
}

# ─────────────────────────────────────────────────────────────
# Tool 2 — Custom date / range extraction (report_date_agent)
# ─────────────────────────────────────────────────────────────
TOOL_EXTRACT_REPORT_DATES = {
    "type": "function",
    "function": {
        "name": "extract_report_dates",
        "description": (
            "Extract a specific date or date range from the user's message for "
            "a custom solar-generation report. Use this when the user mentions "
            "a date, e.g. 'report for 5-6-2026', 'last week', 'June 1 to June 15'. "
            "Do NOT use for today/yesterday (those are handled by menu options 1/2)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "The raw user message containing the date or range.",
                },
                "today": {
                    "type": "string",
                    "description": "Today's date in ISO format YYYY-MM-DD.",
                },
            },
            "required": ["message", "today"],
        },
    },
}

# ─────────────────────────────────────────────────────────────
# Tool 3 — Menu intent resolver (report_date_agent)
# ─────────────────────────────────────────────────────────────
TOOL_RESOLVE_MENU_INTENT = {
    "type": "function",
    "function": {
        "name": "resolve_menu_intent",
        "description": (
            "Classify the user's free-text message into one of the main-menu "
            "options: REPORT, TICKET, PLANT STATUS, SUPPORT, or MY ACCOUNT. "
            "Use this when the user is at the main menu and sends something that "
            "is NOT a direct keyword match — e.g. 'meri report bhejo', "
            "'inverter band ho gaya', 'show plant live data'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "The user's raw message.",
                },
                "current_step": {
                    "type": "string",
                    "description": "The session step the user is currently on.",
                    "enum": ["awaiting_menu_choice"],
                },
            },
            "required": ["message", "current_step"],
        },
    },
}

# ─────────────────────────────────────────────────────────────
# Tool 4 — Human / warm reply generator (human_reply_agent)
# ─────────────────────────────────────────────────────────────
TOOL_GENERATE_HUMAN_REPLY = {
    "type": "function",
    "function": {
        "name": "generate_human_reply",
        "description": (
            "Generate a warm, human-sounding WhatsApp reply for a specific "
            "error or situation — e.g. invalid date, session expired, "
            "future date requested, report being generated. Use this whenever "
            "you need to send a friendly status or error message to the user."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "situation": {
                    "type": "string",
                    "description": "The HumanSituation enum value.",
                    "enum": [
                        "invalid_choice",
                        "invalid_date",
                        "future_date",
                        "invalid_date_range",
                        "session_expired",
                        "no_plants",
                        "error_fallback",
                        "unrecognized_input",
                        "report_requested",
                        "custom_prompt",
                        "ticket_title_prompt",
                        "ticket_description_prompt",
                        "ticket_image_prompt",
                        "ticket_invalid_title",
                        "ticket_invalid_description",
                    ],
                },
                "user_message": {
                    "type": "string",
                    "description": (
                        "The original user message — used for language detection "
                        "and tone-matching. Pass empty string if not available."
                    ),
                },
            },
            "required": ["situation", "user_message"],
        },
    },
}

# ─────────────────────────────────────────────────────────────
# Tool 5 — Greeting / restart detection (report_date_agent)
# ─────────────────────────────────────────────────────────────
TOOL_IS_GREETING = {
    "type": "function",
    "function": {
        "name": "is_greeting",
        "description": (
            "Check if the user's message is a greeting or session-restart command "
            "(e.g. Hi, Hello, Start, Menu, Namaste, Kem cho). "
            "Returns true/false. Use this when you are unsure if the user wants "
            "to restart the conversation."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "The raw user message to check.",
                }
            },
            "required": ["message"],
        },
    },
}

# ─────────────────────────────────────────────────────────────
# Master list — pass this to get_tool_call_response()
# ─────────────────────────────────────────────────────────────
ORCHESTRATOR_TOOLS: list[dict] = [
    TOOL_ANSWER_FAQ,
    TOOL_EXTRACT_REPORT_DATES,
    TOOL_RESOLVE_MENU_INTENT,
    TOOL_GENERATE_HUMAN_REPLY,
    TOOL_IS_GREETING,
]

# Convenience lookup: tool_name → tool definition
TOOL_REGISTRY: dict[str, dict] = {
    t["function"]["name"]: t for t in ORCHESTRATOR_TOOLS
}
