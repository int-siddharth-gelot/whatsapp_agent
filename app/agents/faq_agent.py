"""
app/agents/faq_agent.py

Thin wrapper over pipeline_vector.retirval.FaqRetriever.
All retrieval logic lives in pipeline_vector/; this module is the
agents-layer entry point so handlers never import from pipeline_vector
directly.
"""

from app.pipeline_vector.retirval import FaqRetriever

# Module-level singleton — loading the retriever is expensive.
_faq_retriever: FaqRetriever | None = None


def get_faq_retriever() -> FaqRetriever:
    """Return the shared FaqRetriever singleton, creating it lazily."""
    global _faq_retriever
    if _faq_retriever is None:
        _faq_retriever = FaqRetriever()
    return _faq_retriever


async def answer_faq(query: str) -> dict | None:
    """
    Answer a free-text FAQ query.

    Returns:
        {"answer": str, "source_file": str|None, "page": int|None}
        or None if no confident answer was found.
    """
    retriever = get_faq_retriever()
    return await retriever.best_answer(query)
