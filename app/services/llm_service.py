
import os
import json
import logging
from groq import AsyncGroq

logger = logging.getLogger(__name__)

_client: AsyncGroq | None = None

DEFAULT_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")


def get_client() -> AsyncGroq:
    """Lazily create a single shared AsyncGroq client."""
    global _client
    if _client is None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is not set in environment")
        _client = AsyncGroq(api_key=api_key)
    return _client

async def get_llm_response(
    user_message: str,
    system_prompt: str,
    max_tokens: int = 256,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.7,
) -> str:
    """
    Send a single-turn request to Groq and return the raw text response.
    Raises on API errors so callers can decide on fallback behavior.
    """
    client = get_client()
    response = await client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    return response.choices[0].message.content.strip()


def parse_json_response(text: str) -> dict:
    """
    Strip common Markdown code-fence wrappers (```json ... ```) and parse JSON.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
        if cleaned.endswith("```"):
            cleaned = cleaned[: -3]
        cleaned = cleaned.strip()
    return json.loads(cleaned)


# ─────────────────────────────────────────────────────────────
# Tool-calling API  (Groq function-calling)
# ─────────────────────────────────────────────────────────────

class ToolCallResult:
    """Holds the LLM's chosen tool name and its parsed arguments."""

    def __init__(self, tool_name: str, arguments: dict, call_id: str = ""):
        self.tool_name  = tool_name      # e.g. "answer_faq"
        self.arguments  = arguments      # e.g. {"query": "what is the warranty?"}
        self.call_id    = call_id        # Groq's internal call id (for multi-turn)

    def __repr__(self) -> str:
        return f"ToolCallResult(tool={self.tool_name!r}, args={self.arguments})"


async def get_tool_call_response(
    user_message: str,
    system_prompt: str,
    tools: list[dict],                  # Groq-format tool definitions
    model: str = DEFAULT_MODEL,
    max_tokens: int = 256,
    temperature: float = 0.0,          # 0 = deterministic tool selection
) -> ToolCallResult | None:
    """
    Send *user_message* to Groq with a list of *tools* and let the LLM
    decide which tool to call and with what arguments.

    Args:
        user_message:  The raw WhatsApp text from the user.
        system_prompt: Context / instructions for the LLM.
        tools:         List of Groq tool definitions (see tool_schemas.py).
        model:         Groq model to use (must support tool-calling).
        max_tokens:    Token budget for the LLM response.
        temperature:   Keep at 0 for deterministic routing.

    Returns:
        ToolCallResult(tool_name, arguments, call_id)  — if the LLM chose a tool.
        None — if the LLM responded with plain text instead of a tool call
               (e.g. it couldn't confidently route the message).

    Example:
        result = await get_tool_call_response(
            user_message="report for 5-6-2026",
            system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
            tools=ORCHESTRATOR_TOOLS,
        )
        if result:
            print(result.tool_name)   # "extract_report_dates"
            print(result.arguments)   # {"message": "report for 5-6-2026", "today": "2026-06-25"}
    """
    client = get_client()

    response = await client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
        tools=tools,
        tool_choice="auto",             # let LLM decide; use "required" to force a pick
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_message},
        ],
    )

    message = response.choices[0].message

    # LLM chose to call a tool
    if message.tool_calls:
        call = message.tool_calls[0]           # take the first tool call
        try:
            args = json.loads(call.function.arguments)
        except (json.JSONDecodeError, TypeError):
            logger.warning(
                "get_tool_call_response: could not parse tool args: %r",
                call.function.arguments,
            )
            args = {}

        logger.info(
            "get_tool_call_response: tool=%r args=%r",
            call.function.name, args,
        )
        return ToolCallResult(
            tool_name=call.function.name,
            arguments=args,
            call_id=call.id,
        )

    # LLM responded with plain text (no tool selected)
    logger.info(
        "get_tool_call_response: LLM returned plain text, no tool chosen. "
        "msg=%r", (message.content or "")[:120],
    )
    return None