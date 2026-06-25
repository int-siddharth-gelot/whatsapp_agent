
from functools import lru_cache
from typing import Dict, List, Optional

from app.core.logger import logger
from app.pipeline_vector.bm25 import BM25Index
from app.pipeline_vector.embedding import EmbeddingService
from app.pipeline_vector.vector_database import VectorDatabase

# Weight on the vector-search score in the final blend.
# alpha=1.0 -> pure vector search. alpha=0.0 -> pure BM25.
# 0.55 gives semantic search a slight edge — it's the primary signal
# for natural-language questions ("what is X", "how do I Y") where
# the user's exact words may not appear in the PDF. BM25 serves as
# a keyword safety net for exact-match queries.
DEFAULT_ALPHA = 0.55

# Pull more candidates from each method than we ultimately return, so
# the merge has enough overlap/headroom to actually re-rank rather
# than just concatenating two short lists.
CANDIDATE_MULTIPLIER = 5


def _normalize_scores(scored: Dict[str, float]) -> Dict[str, float]:
    """Min-max normalize a {key: score} dict to [0, 1]. A constant
    (zero-range) input maps everything to 1.0 rather than dividing by
    zero — with one result, "relative rank" is undefined anyway."""
    if not scored:
        return {}
    values = scored.values()
    lo, hi = min(values), max(values)
    if hi == lo:
        return {k: 1.0 for k in scored}
    return {k: (v - lo) / (hi - lo) for k, v in scored.items()}


# ── Module-level singletons ──────────────────────────────────
# Every caller (FaqRetriever, main.py startup, ingestion) MUST
# share the same VectorDatabase / BM25Index / EmbeddingService
# instances. Previously each created its own, so the BM25 index
# built at startup was a throwaway local variable and the
# retriever's BM25 was never built (always returned []).

@lru_cache(maxsize=1)
def _get_vector_db() -> VectorDatabase:
    return VectorDatabase()

@lru_cache(maxsize=1)
def _get_bm25() -> BM25Index:
    return BM25Index(_get_vector_db())

@lru_cache(maxsize=1)
def _get_embedding_service() -> EmbeddingService:
    return EmbeddingService()

class HybridSearch:
    """
    Combines VectorDatabase (semantic) and BM25Index (lexical) search
    over the same ingested PDF chunks.

    Usage:
        hybrid = get_hybrid_search()      # use the module singleton
        hybrid.bm25.build()               # do this once at startup,
                                           # and again after any ingest
        results = hybrid.search("warranty terms")
    """
    def __init__(
        self,
        vector_db:         Optional[VectorDatabase]   = None,
        bm25_index:        Optional[BM25Index]        = None,
        embedding_service: Optional[EmbeddingService] = None,
        alpha:             float                      = DEFAULT_ALPHA,
    ) -> None:
        self.vector_db = vector_db or _get_vector_db()
        self.bm25 = bm25_index or _get_bm25()
        self.embeddings = embedding_service or _get_embedding_service()
        self.alpha = alpha

    def search(self, query: str, top_k: int = 4, alpha: Optional[float] = None) -> List[dict]:
        """
        Run vector search and BM25 search for `query`, merge their
        scores by chunk id, and return the top_k blended results.

        Returns a list of {"id", "text", "score", "vector_score",
        "bm25_score", "source_file", "doc_type", "page",
        "chunk_index", "section_title", "metadata"} ordered by
        descending blended score. The extra per-method scores are
        included so callers can debug/tune `alpha` without re-running
        search.
        """
        blend_alpha = self.alpha if alpha is None else alpha
        candidate_k = max(top_k * CANDIDATE_MULTIPLIER, top_k)

        query_vector = self.embeddings.embed_query(query)
        vector_results = self.vector_db.search(query_vector, top_k=candidate_k)
        bm25_results = self.bm25.search(query, top_k=candidate_k)

        if not vector_results and not bm25_results:
            logger.warning("HybridSearch: both vector and BM25 returned no results")
            return []

        vector_scores = {r["id"]: r["score"] for r in vector_results}
        bm25_scores = {r["id"]: r["score"] for r in bm25_results}

        norm_vector = _normalize_scores(vector_scores)
        norm_bm25 = _normalize_scores(bm25_scores)

        # Union of chunks seen by either method, keyed by id for merging.
        all_entries: Dict[str, dict] = {}
        for r in vector_results:
            all_entries[r["id"]] = r
        for r in bm25_results:
            all_entries.setdefault(r["id"], r)

        merged = []
        for key, entry in all_entries.items():
            v_score = norm_vector.get(key, 0.0)
            b_score = norm_bm25.get(key, 0.0)
            blended = blend_alpha * v_score + (1 - blend_alpha) * b_score
            merged.append(
                {
                    "id":            entry["id"],
                    "text":          entry.get("text", ""),
                    "score":         blended,
                    "vector_score":  v_score,
                    "bm25_score":    b_score,
                    "matched_vector": key in vector_scores,
                    "matched_bm25": key in bm25_scores,
                    "source_file":   entry.get("source_file"),
                    "doc_type":      entry.get("doc_type"),
                    "page":          entry.get("page"),
                    "chunk_index":   entry.get("chunk_index"),
                    "section_title": entry.get("section_title"),
                    "section_id": entry.get("section_id"),
                    "metadata":      entry.get("metadata", {}),
                }
            )
        merged.sort(key=lambda r: (r["score"],r.get("vector_score",0),r.get("bm25_score",0)), reverse=True)
        return merged[:top_k]


@lru_cache(maxsize=1)
def get_hybrid_search() -> HybridSearch:
    """Module-level singleton HybridSearch so all callers share the
    same VectorDatabase / BM25Index / EmbeddingService."""
    return HybridSearch()