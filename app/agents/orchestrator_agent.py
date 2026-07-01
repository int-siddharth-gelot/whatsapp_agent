
import logging
import re
from datetime import date
from typing import Any

from app.agents.tool_schemas import ORCHESTRATOR_TOOLS, TOOL_REGISTRY
from app.services.llm_service import ToolCallResult, get_tool_call_response

# ── Real agent implementations ────────────────────────────────
from app.agents.faq_agent import answer_faq
from app.agents.report_date_agent import (
    extract_custom_report_request,
    resolve_intent,
    is_greeting,
    MENU_CHOICE_OPTIONS,
)
from app.agents.human_reply_agent import HumanSituation, human_reply

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
# Orchestrator system prompt
# ─────────────────────────────────────────────────────────────

_ORCHESTRATOR_SYSTEM_PROMPT = """
You are the routing brain of IntelliSolar's WhatsApp chatbot.

Your ONLY job is to look at the user's message and call the correct tool.
You must ALWAYS call a tool — never reply with plain text.

Routing rules (in priority order):
0. If context says current_step is awaiting_ticket_submenu
   → call resolve_ticket_submenu. Do not call answer_faq for 1, 2,
     create ticket, check status, ticket status, or similar replies.

1. If the message is a greeting / restart (Hi, Hello, Start, Namaste…)
   → call  is_greeting

2. If the message is at the main menu and the user is trying to pick
   REPORT / TICKET / PLANT STATUS / SUPPORT / MY ACCOUNT but didn't
   type the exact keyword
   → call  resolve_menu_intent

3. If the message mentions a specific date or date range for a report
   (e.g. "report for 5-6-2026", "last week report", "June 1 to 15")
   → call  extract_report_dates

4. If the message asks a general question about the product, system,
   warranty, installation, or anything that sounds like an FAQ/manual
   question and no menu/session-specific rule above applies
   → call  answer_faq

5. If you need to send a friendly error/status message to the user
   (invalid date, session expired, report generating…)
   → call  generate_human_reply

When in doubt between FAQ and report dates — prefer extract_report_dates
if any date-like token appears in the message.
""".strip()


def _resolve_ticket_submenu(message: str) -> int | None:
    """Return 1=create ticket, 2=check status, or None."""
    normalized = re.sub(r"\s+", " ", (message or "").upper()).strip()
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
# Tool executor  — maps tool_name → real Python function call
# ─────────────────────────────────────────────────────────────

async def _execute_tool(result: ToolCallResult) -> Any:
    """
    Call the real Python implementation for the tool the LLM selected.

    Each branch:
    - Pulls arguments from result.arguments (the LLM-provided dict).
    - Applies any runtime defaults (e.g. today's date).
    - Calls the actual agent function.
    - Returns whatever that function returns.
    """
    name = result.tool_name
    args = result.arguments

    logger.info("_execute_tool: executing tool=%r with args=%r", name, args)

    # ── Tool 1: answer_faq ────────────────────────────────────
    if name == "answer_faq":
        query = args.get("query", "")
        return await answer_faq(query)

    # ── Tool 2: extract_report_dates ──────────────────────────
    if name == "extract_report_dates":
        message = args.get("message", "")
        today_raw = args.get("today")
        try:
            today = date.fromisoformat(today_raw) if today_raw else date.today()
        except ValueError:
            today = date.today()
        return await extract_custom_report_request(message, today)

    # ── Tool 3: resolve_menu_intent ───────────────────────────
    if name == "resolve_menu_intent":
        message      = args.get("message", "")
        current_step = args.get("current_step", "awaiting_menu_choice")
        return await resolve_intent(message, current_step, MENU_CHOICE_OPTIONS)

    # ── Tool 4: generate_human_reply ──────────────────────────
    if name == "generate_human_reply":
        situation_raw = args.get("situation", "error_fallback")
        user_message  = args.get("user_message", "")
        try:
            situation = HumanSituation(situation_raw)
        except ValueError:
            situation = HumanSituation.ERROR_FALLBACK
        return await human_reply(situation, user_message=user_message)

    # ── Tool 5: is_greeting ───────────────────────────────────
    if name == "is_greeting":
        message = args.get("message", "")
        return is_greeting(message)

    # ── Tool 6: resolve_ticket_submenu ───────────────────────
    if name == "resolve_ticket_submenu":
        message = args.get("message", "")
        return _resolve_ticket_submenu(message)

    # ── Unknown tool (should never happen) ───────────────────
    logger.error("_execute_tool: unknown tool=%r — skipping", name)
    return None


# ─────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────

class OrchestratorResult:
    """Wraps the output of an orchestrated tool call."""

    def __init__(
        self,
        tool_name: str,
        arguments: dict,
        output: Any,
    ):
        self.tool_name = tool_name    # which tool was called
        self.arguments = arguments   # what args the LLM passed
        self.output    = output      # the actual return value of the agent

    def __repr__(self) -> str:
        return (
            f"OrchestratorResult("
            f"tool={self.tool_name!r}, "
            f"output={str(self.output)[:80]!r})"
        )


async def orchestrate(
    user_message: str,
    context: dict | None = None,
) -> OrchestratorResult | None:
    """
    Route *user_message* to the correct agent tool via Groq's tool-calling.

    Args:
        user_message: Raw text from the WhatsApp user.
        context:      Optional dict with runtime state (e.g. {"today": "2026-06-25"}).
                      Currently unused but available for future prompt enrichment.

    Returns:
        OrchestratorResult(tool_name, arguments, output)  on success.
        None if the LLM didn't select any tool (very unlikely with "required").

    Example
    -------
        result = await orchestrate("report for 5 june 2026")
        if result:
            print(result.tool_name)   # "extract_report_dates"
            print(result.output)      # {"is_custom_report": True, "start_date": "2026-06-05", ...}

        result = await orchestrate("what is the warranty on inverters?")
        if result:
            print(result.tool_name)   # "answer_faq"
            print(result.output)      # {"answer": "...", "source_file": "...", "page": 4}
    """
    logger.info("orchestrate: routing message=%r", user_message[:80])
    context = context or {}
    current_step = context.get("current_step") or context.get("step")
    system_prompt = _ORCHESTRATOR_SYSTEM_PROMPT
    if current_step:
        system_prompt = (
            f"{_ORCHESTRATOR_SYSTEM_PROMPT}\n\n"
            f"Runtime context:\ncurrent_step={current_step}"
        )

    # Ask Groq to pick a tool
    tool_call = await get_tool_call_response(
        user_message=user_message,
        system_prompt=system_prompt,
        tools=ORCHESTRATOR_TOOLS,
        temperature=0.0,          # deterministic routing
        max_tokens=256,
    )

    if tool_call is None:
        logger.warning(
            "orchestrate: LLM returned no tool call for message=%r — "
            "falling back to answer_faq",
            user_message[:80],
        )
        # Safe fallback: treat it as an FAQ query
        output = await answer_faq(user_message)
        return OrchestratorResult(
            tool_name="answer_faq",
            arguments={"query": user_message},
            output=output,
        )

    # Execute the selected tool
    output = await _execute_tool(tool_call)

    return OrchestratorResult(
        tool_name=tool_call.tool_name,
        arguments=tool_call.arguments,
        output=output,
    )


# ─────────────────────────────────────────────────────────────
# Utility: list all registered tools (for debugging / admin)
# ─────────────────────────────────────────────────────────────

def list_tools() -> list[dict]:
    """Return a summary of all registered tools (name + description)."""
    return [
        {
            "name":        t["function"]["name"],
            "description": t["function"]["description"][:120],
        }
        for t in ORCHESTRATOR_TOOLS
    ]
