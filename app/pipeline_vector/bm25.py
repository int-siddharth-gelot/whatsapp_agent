
import re
from typing import List, Optional

from rank_bm25 import BM25Okapi

from app.core.logger import logger
from app.pipeline_vector.vector_database import VectorDatabase

_TOKEN_RE = re.compile(r"[a-z0-9]+")

def _tokenize(text: str) -> List[str]:
    """Lowercase, alphanumeric-only tokenization. Simple and fast —
    good enough for BM25, which cares about term overlap, not
    linguistic nuance."""
    return _TOKEN_RE.findall(text.lower())

class BM25Index:
    """
    In-memory BM25Okapi index over ingested PDF chunks.

    Usage:
        index = BM25Index()
        index.build()                  # scrolls Qdrant, builds index
        results = index.search("warranty terms")
    """

    def __init__(self, vector_db: Optional[VectorDatabase] = None) -> None:
        # Reuse VectorDatabase purely as a Qdrant client accessor —
        # this keeps "how do we talk to Qdrant" in one place.
        self._vector_db = vector_db or VectorDatabase()
        self._bm25: Optional[BM25Okapi] = None
        self._entries: List[dict] = []  # parallel to the corpus, by index

    @property
    def is_built(self) -> bool:
        return self._bm25 is not None

    def build(self, scroll_batch_size: int = 256) -> int:
        """
        Rebuild the BM25 index from scratch by scrolling every point
        out of the Qdrant collection. Call this once at startup, and
        again any time chunks are upserted/deleted, so BM25 results
        stay consistent with vector search results.

        Returns the number of chunks indexed.
        """
        if not self._vector_db.collection_exists():
            logger.warning(
                "BM25Index: collection %r does not exist yet — "
                "indexing 0 chunks. Has ingestion been run?",
                self._vector_db.collection_name,
            )
            self._bm25 = None
            self._entries = []
            return 0

        entries: List[dict] = []
        offset = None
        client = self._vector_db._client  # same client vector_database.py uses

        while True:
            points, offset = client.scroll(
                collection_name=self._vector_db.collection_name,
                limit=scroll_batch_size,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                entries.append(
                    {
                        "id":            str(point.id),
                        "text":          payload.get("text", ""),
                        "source_file":   payload.get("source_file"),
                        "doc_type":      payload.get("doc_type"),
                        "page":          payload.get("page"),
                        "chunk_index":   payload.get("chunk_index"),
                        "section_title": payload.get("section_title"),
                        "metadata":      {k: v for k, v in payload.items() if k != "text"},
                    }
                )
            if offset is None:
                break

        self._entries = entries
        corpus = [_tokenize(e["text"]) for e in entries]

        if not corpus:
            logger.warning("BM25Index: 0 chunks found, BM25 index is empty")
            self._bm25 = None
            return 0

        self._bm25 = BM25Okapi(corpus)
        logger.info("BM25Index: built index over %d chunks", len(entries))
        return len(entries)

    def search(self, query: str, top_k: int = 4) -> List[dict]:
        """
        BM25-search the in-memory index for the closest chunks to
        query.

        Returns a list of {"id", "text", "score", "source_file",
        "doc_type", "page", "chunk_index", "section_title",
        "metadata"}, ordered by descending BM25 score. Returns an
        empty list if the index hasn't been built yet or has no
        entries — callers should call build() first.
        """
        if self._bm25 is None or not self._entries:
            logger.warning("BM25Index: search called before a successful build()")
            return []

        tokenized_query = _tokenize(query)
        scores = self._bm25.get_scores(tokenized_query)

        ranked = sorted(
            range(len(scores)), key=lambda i: scores[i], reverse=True
        )[:top_k]

        return [
            {**self._entries[i], "score": float(scores[i])}
            for i in ranked
            if scores[i] > 0  # exclude entries with zero term overlap
        ]