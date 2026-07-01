
from dataclasses import dataclass
from typing import List, Optional, TypedDict

from app.core.logger import logger
from app.pipeline_vector.hybrid_search import DEFAULT_ALPHA, HybridSearch, get_hybrid_search
from app.services.llm_service import get_llm_response
from app.pipeline_vector.reranker import get_reranker_service
# Below this blended score, we don't trust the top match enough to
# spend an LLM call on it — better to return None and let the caller
# fall back to a human handoff / default message than to confidently
# synthesize an answer from irrelevant chunks. Tune against your own
# document set and real query logs.
DEFAULT_CONFIDENCE_THRESHOLD = 0.18

DEFAULT_TOP_K = 12

# How many of the top retrieved chunks actually get passed to the LLM
# as context. With 1200-char chunks, 5 chunks ≈ 6000 chars of context
# — well within Groq's context window and enough to cover multi-section
# answers without missing relevant content that landed in chunks 4-5.
CONTEXT_CHUNK_COUNT = 5

_SYNTHESIS_SYSTEM_PROMPT = """
You answer questions using ONLY the provided context, which was retrieved
from a knowledge base of ingested PDF documents.

Rules:
- Answer using only facts present in the context below. Do not use
  outside knowledge, and do not guess.
- If the context does not contain enough information to answer, say
  so plainly (e.g. "I don't have that information") rather than
  guessing or making something up.
- Give a COMPLETE and DETAILED answer. If the user asks for an explanation
  ("samjao", "explain", "what is", "describe", "tell me about"), cover all
  relevant details from the context — steps, sub-components, purpose, and
  how it works. Do not cut the answer short.
- This will be sent as a WhatsApp message — avoid excessive bullet-point
  walls, but paragraphs and numbered steps are fine for complex topics.
- Do NOT mention, cite, or reference the source file, page number, or
  the word "context"/"document" anywhere in your answer. Write as if
  you simply know the answer. The source will be attached separately.
""".strip()

@dataclass
class RetrievedChunk:
    text: str
    score: float
    vector_score: float
    bm25_score: float
    source_file: Optional[str]
    page: Optional[int]
    reranker_score: float | None = None

class AnswerResult(TypedDict):
    answer: str
    source_file: Optional[str]
    page: Optional[int]

class FaqRetriever:
    """
    Thin, caller-friendly layer over HybridSearch + LLM answer
    synthesis. (Class name kept as FaqRetriever for backward
    compatibility with existing imports — it now serves general
    ingested-PDF retrieval, not just FAQs.)

    Usage:
        retriever = FaqRetriever()

        # Show several candidate chunks (e.g. for a "did you mean" UI):
        matches = retriever.search("how do I cancel")

        # Get a structured answer + source, or None:
        result = await retriever.best_answer("how do I cancel")
        if result is None:
            # fall back to human handoff / default reply
            ...
        else:
            print(result["answer"], result["source_file"], result["page"])

        # Or, for callers that just want a single ready-to-send string
        # with the reference line already appended:
        text = await retriever.best_answer_text("how do I cancel")
    """
    def __init__(
        self,
        hybrid_search: Optional[HybridSearch] = None,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        context_chunk_count: int = CONTEXT_CHUNK_COUNT,
    ) -> None:
        self.hybrid = hybrid_search or get_hybrid_search()
        self.reranker = get_reranker_service()
        self.confidence_threshold = confidence_threshold
        self.context_chunk_count = context_chunk_count

    def search(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        alpha: float = DEFAULT_ALPHA,
    ) -> List[RetrievedChunk]:
        
        if not query or not query.strip():
            logger.warning("FaqRetriver: Search called with the empty")
            return []
        
        candidate_k = max(top_k * 3,20)
        
        raw_results = self.hybrid.search(
            query,
            top_k=candidate_k,
            alpha=alpha,
        )

        logger.info(
            "FaqRetriver: Reranking %d candidates",
            len(raw_results)
        )

        raw_results = self.reranker.rerank(
            query=query,
                chunks=raw_results,
                top_k=top_k
            )

        return [
            RetrievedChunk(
                text=r.get("text",""),
                score=r["score"],
                vector_score=r["vector_score"],
                bm25_score=r["bm25_score"],
                reranker_score = r.get("reranker_score",0.0),
                source_file=r.get("source_file"),
                page=r.get("page"),
            )
            for r in raw_results
        ]

    async def best_answer(
        self,
        query: str,
        alpha: float = DEFAULT_ALPHA,
        top_k: int = DEFAULT_TOP_K,
        confidence_threshold: Optional[float] = None,
    ) -> Optional[AnswerResult]:
        """
        Single LLM-synthesized answer for `query`, returned as
        {"answer": str, "source_file": str|None, "page": int|None}, or
        None if either nothing relevant was found, or the best match's
        blended score falls below the confidence threshold (no LLM
        call is made in that case — saves cost and avoids
        hallucinating from irrelevant context).

        The answer string itself never contains an inline citation —
        source_file/page are returned as separate fields so callers
        can render the reference however fits their UI (e.g.
        handler.py appends " Source: ..." as its own line under the
        answer). Use best_answer_text() if you just want a single
        ready-to-send string instead.

        This is `async` — callers MUST `await` it.
        """
        threshold = (
            self.confidence_threshold
            if confidence_threshold is None
            else confidence_threshold
        )

        matches = self.search(query, top_k=top_k, alpha=alpha)
        if not matches:
            logger.info("FaqRetriever: no match found for query=%r", query)
            return None

        top = matches[0]
        if top.score < threshold:
            logger.info(
                "FaqRetriever: best match for query=%r scored %.3f, "
                "below threshold %.3f — declining to answer",
                query, top.score, threshold,
            )
            return None

        context_chunks = matches[: self.context_chunk_count]
        answer_text = await self._synthesize_answer(query, context_chunks)

        return {
            "answer": answer_text,
            # Cite the single best-matching chunk's source, not just
            # "whatever the LLM was shown" in aggregate — this is the
            # chunk that actually cleared the confidence threshold.
            "source_file": top.source_file,
            "page": top.page,
        }

    async def best_answer_text(
        self,
        query: str,
        alpha: float = DEFAULT_ALPHA,
        top_k: int = DEFAULT_TOP_K,
        confidence_threshold: Optional[float] = None,
    ) -> Optional[str]:
        """
        Convenience wrapper over best_answer() for callers that just
        want a single string: the answer, with a clean
        "Source: file.pdf, page N" line appended below it. Returns
        None under the same conditions best_answer() does.
        """
        result = await self.best_answer(
            query, alpha=alpha, top_k=top_k, confidence_threshold=confidence_threshold
        )
        if result is None:
            return None
        return self._format_with_reference(result)

    @staticmethod
    def _format_with_reference(result: AnswerResult) -> str:
        """
        Append a single, consistently-formatted reference line below
        the answer — e.g.:

            The iSolarCloud App is a mobile application used for
            power plant management. It provides plant operation
            analysis and enables intelligent mobile O&M.

            Source: user_manual_1.pdf, page 87

        If source_file is missing (e.g. a raw-chunk fallback with no
        metadata), the reference line is omitted entirely rather than
        printing "Source: unknown".
        """
        answer = result["answer"].strip()
        source_file = result.get("source_file")
        page = result.get("page")

        if not source_file:
            return answer

        ref = f"Source: {source_file}"
        if page:
            ref += f", page {page}"

        return f"{answer}\n\n{ref}"

    async def _synthesize_answer(
        self,
        query: str,
        chunks: List[RetrievedChunk],
    ) -> str:
        """
        Build a context block from the retrieved chunks and ask the
        LLM to answer the query using only that context.

        The [Source: ...] tags below are for the LLM's own
        understanding of which chunk came from where — useful context
        for it to reason with — but the system prompt explicitly
        forbids repeating that tag format back in the answer. The
        actual user-facing citation is added separately by
        best_answer()/best_answer_text(), in code, not by the model.

        Falls back to returning the single best chunk's raw text if
        the LLM call fails, so a transient LLM outage degrades to
        "here's the most relevant excerpt" rather than no answer at
        all.
        """
        context_block = "\n\n".join(
            f"[Source: {c.source_file or 'unknown'}"
            f"{f', page {c.page}' if c.page else ''}]\n{c.text}"
            for c in chunks
        )

        user_prompt = (
            f"Context:\n{context_block}\n\n"
            f"Question: {query}\n\n"
            "Answer the question using only the context above."
        )

        try:
            answer = await get_llm_response(
                user_prompt,
                _SYNTHESIS_SYSTEM_PROMPT,
                max_tokens=1500,
            )
        except Exception:
            logger.exception(
                "FaqRetriever: LLM synthesis failed for query=%r — "
                "falling back to best raw chunk",
                query,
            )
            return chunks[0].text or ""

        answer = (answer or "").strip()
        if not answer:
            logger.warning(
                "FaqRetriever: LLM returned empty synthesis for query=%r — "
                "falling back to best raw chunk",
                query,
            )
            return chunks[0].text or ""

        return answer