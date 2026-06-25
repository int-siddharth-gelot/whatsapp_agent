"""
app/agents/human_reply_agent.py

LLM-backed agent that generates warm, human-sounding WhatsApp replies
for each HumanSituation. Migrated from app/helper/human_reponse.py —
code is identical; only the module path has changed.

Public API:
    human_reply(situation, user_message="", context=None) -> str
    clear_reply_cache() -> None
    cache_stats() -> dict
"""

import hashlib
import logging
import time
from enum import Enum
from typing import Optional

# ── CHANGE 1 ──────────────────────────────────────────────────
# Import SITUATION_MSG_KEY so _STATIC_FALLBACKS is built from
# MSG (single source of truth) instead of duplicating strings here.
from app.helper.constant import MSG, SITUATION_MSG_KEY
# ──────────────────────────────────────────────────────────────

from app.services.llm_service import get_llm_response
from app.agents.prompts.human_reply_prompt import (
    SYSTEM_PROMPT_BASE,
    SITUATION_CONTEXT,
    LANGUAGE_INSTRUCTION,
)

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
# Situation registry
# ─────────────────────────────────────────────────────────────
class HumanSituation(str, Enum):
    INVALID_CHOICE             = "invalid_choice"
    INVALID_DATE               = "invalid_date"
    FUTURE_DATE                = "future_date"
    INVALID_DATE_RANGE         = "invalid_date_range"
    SESSION_EXPIRED            = "session_expired"
    NO_PLANTS                  = "no_plants"
    ERROR_FALLBACK             = "error_fallback"
    UNRECOGNIZED_INPUT         = "unrecognized_input"
    REPORT_REQUESTED           = "report_requested"
    CUSTOM_PROMPT              = "custom_prompt"
    TICKET_TITLE_PROMPT        = "ticket_title_prompt"        # ← add
    TICKET_DESCRIPTION_PROMPT  = "ticket_description_prompt"  # ← add
    TICKET_IMAGE_PROMPT        = "ticket_image_prompt"        # ← add
    TICKET_INVALID_TITLE       = "ticket_invalid_title"       # ← add
    TICKET_INVALID_DESCRIPTION = "ticket_invalid_description" # ← add

# ─────────────────────────────────────────────────────────────
# Static fallbacks  (used when LLM fails or cache is cold)
# ── CHANGE 2 ──────────────────────────────────────────────────
# Built dynamically from MSG + SITUATION_MSG_KEY (constant.py).
# No strings duplicated here — update MSG in constant.py only.
# ──────────────────────────────────────────────────────────────

_STATIC_FALLBACKS: dict[HumanSituation, str] = {
    HumanSituation(sit): MSG[key]
    for sit, key in SITUATION_MSG_KEY.items()
}

# ─────────────────────────────────────────────────────────────
# Situation prompts  (what we tell the LLM about each situation)
# ─────────────────────────────────────────────────────────────

_SITUATION_CONTEXT: dict[HumanSituation, str] = {
    HumanSituation(k): v for k, v in SITUATION_CONTEXT.items()
}

# ─────────────────────────────────────────────────────────────
# Language detection  (lightweight, no external library)
# ─────────────────────────────────────────────────────────────

def _detect_language(text: str) -> str:
    """
    Rough language detection from the user's message.
    Returns: "hindi", "gujarati", or "english"
    """
    if not text:
        return "english"

    # Devanagari Unicode block: U+0900–U+097F
    devanagari = sum(1 for c in text if "\u0900" <= c <= "\u097F")
    # Gujarati Unicode block: U+0A80–U+0AFF
    gujarati   = sum(1 for c in text if "\u0A80" <= c <= "\u0AFF")

    if gujarati > 0:
        return "gujarati"
    if devanagari > 0:
        return "hindi"

    # Transliterated Hindi keywords (common in WhatsApp messages)
    hindi_keywords = {
        "muje", "mujhe", "mera", "meri", "karo", "karna", "bhejo",
        "do", "dena", "chahiye", "report", "batao", "aaj", "kal",
        "abhi", "plant", "solar", "report", "dijiye", "dijie",
    }
    words = set(text.lower().split())
    if len(words & hindi_keywords) >= 2:
        return "hindi"

    return "english"

_LANGUAGE_INSTRUCTION: dict[str, str] = LANGUAGE_INSTRUCTION

# ─────────────────────────────────────────────────────────────
# Response cache  (in-process, keyed by situation + language)
# ─────────────────────────────────────────────────────────────
_CACHE: dict[str, tuple[str, float]] = {}
_CACHE_TTL_SEC = 3600  # 1 hour — situations don't change fast

# How many variants to cycle through per situation+language
# so the bot doesn't feel robotic on repeated errors.
_VARIANT_COUNT = 3

def _cache_key(situation: HumanSituation, language: str, variant: int) -> str:
    return f"{situation.value}:{language}:{variant}"

def _cache_get(key: str) -> Optional[str]:
    entry = _CACHE.get(key)
    if not entry:
        return None
    text, expires_at = entry
    if time.time() > expires_at:
        _CACHE.pop(key, None)
        return None
    return text

def _cache_set(key: str, text: str) -> None:
    _CACHE[key] = (text, time.time() + _CACHE_TTL_SEC)

def _variant_index(user_message: str, count: int) -> int:
    """
    Pick a variant index (0..count-1) deterministically from the
    user's message so the same message always gets the same variant,
    but different messages rotate through them.
    """
    h = int(hashlib.md5(user_message.encode()).hexdigest(), 16)
    return h % count

# ─────────────────────────────────────────────────────────────
# Core LLM call
# ─────────────────────────────────────────────────────────────

async def _llm_generate(
    situation: HumanSituation,
    language: str,
    user_message: str,
    context: Optional[dict],
) -> Optional[str]:
    """
    Call the LLM to generate a warm, human reply for the given situation.
    Returns the reply string or None on failure.
    """
    situation_desc   = _SITUATION_CONTEXT[situation]
    lang_instruction = _LANGUAGE_INSTRUCTION.get(language, _LANGUAGE_INSTRUCTION["english"])

    context_str = ""
    if context:
        # Only include safe, useful context keys — never DB data
        safe = {
            k: v for k, v in context.items()
            if k in ("bad_input", "start_date", "end_date", "plant_name", "date")
            and v is not None
        }
        if safe:
            context_str = f"\nContext about this specific situation: {safe}"
    
    user_prompt = (
        f"Situation: {situation_desc}\n"
        f"User's original message: \"{user_message}\"\n"
        f"{context_str}\n\n"
        f"{lang_instruction}\n"
        "Write a single, natural WhatsApp reply for this situation. "
        "Do not include any JSON, formatting, or preamble — just the message text."
    )
    try:
        reply = await get_llm_response(
            user_prompt,
            SYSTEM_PROMPT_BASE,
            max_tokens=120,
        )
        reply = reply.strip().strip('"').strip()
        if not reply:
            raise ValueError("Empty LLM response")
        return reply
    except Exception:
        logger.exception(
            "_llm_generate: failed for situation=%s language=%s",
            situation, language,
        )
        return None 
         
# ─────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────
async def human_reply(
    situation: HumanSituation,
    user_message: str = "",
    context: Optional[dict] = None,
) -> str:
    """
    Return a warm, human-sounding reply for *situation*.

    Flow:
      1. Detect language from user_message.
      2. Pick a variant index so repeated errors don't feel identical.
      3. Check cache for this (situation, language, variant).
      4. On cache miss — call LLM, store result in cache.
      5. On LLM failure — return static fallback (always safe).

    Args:
        situation:    One of HumanSituation enum values.
        user_message: The raw text the user sent (used for language
                      detection and variant selection).
        context:      Optional dict with safe extra info for the LLM
                      (e.g. {"bad_input": "13-13-2026"}).
    Returns:
        A reply string — guaranteed never to be empty.
    """
    language = _detect_language(user_message)
    variant  = _variant_index(user_message, _VARIANT_COUNT)
    key      = _cache_key(situation, language, variant)

    logger.info(
        "human_reply: situation=%s language=%s variant=%d user_msg=%r",
        situation, language, variant, user_message[:60],
    )
    # Cache hit
    cached = _cache_get(key)
    if cached:
        logger.info("human_reply: cache hit for key=%s", key)
        return cached
    # LLM generate
    reply = await _llm_generate(situation, language, user_message, context)
    if reply:
        _cache_set(key, reply)
        logger.info("human_reply: LLM reply cached key=%s", key)
        return reply
    # Static fallback — guaranteed non-empty
    fallback = _STATIC_FALLBACKS.get(
        situation,
        "I'm having trouble right now. Please try again shortly.",
    )
    logger.warning(
        "human_reply: LLM failed — using static fallback for situation=%s", situation
    )
    return fallback

## reply the cache here
def clear_reply_cache() -> None:
    """
    Clear the entire response cache.
    Call this after updating static fallbacks or LLM prompts in production.
    """
    _CACHE.clear()
    logger.info("human_reply: cache cleared")

def cache_stats() -> dict:
    """Return current cache stats for monitoring."""
    now  = time.time()
    live = sum(1 for _, (_, exp) in _CACHE.items() if exp > now)
    return {
        "total_entries": len(_CACHE),
        "live_entries":  live,
        "expired":       len(_CACHE) - live,
    }
