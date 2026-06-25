
import os
from functools import lru_cache
from typing import List, Optional
from ollama import Client
from app.core.logger import logger

EMBEDDING_MODEL      = "nomic-embed-text"
EMBEDDING_DIMENSIONS = 768  # keep in sync with VECTOR_SIZE / EMBEDDING_SIZE in vector_database.py

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX    = "search_query: "

# Smaller batches = less peak RAM on Ollama, faster first response.
BATCH_SIZE = 32
# Must be >= CHUNK_SIZE_CHARS in pdf_parser.py (currently 1200) so the
# embedding actually represents the full chunk text. nomic-embed-text's
# 2048-token context limit ≈ 8000 chars of English, so 1200 is safe.
# The previous value (800) silently truncated the bottom third of every
# large chunk before embedding — making that content invisible to
# semantic search and badly degrading retrieval quality.
MAX_INPUT_CHARS = 1200

@lru_cache(maxsize=1)
def _get_client() -> Client:
    """
    Module-level singleton Ollama client.
    Created once and reused across all EmbeddingService instances,
    avoiding repeated TCP handshakes on every request.
    """
    host = os.environ.get("OLLAMA_HOST") or None
    return Client(host=host)

class EmbeddingService:
    """
    Ollama-backed embedder for arbitrary text chunks and free-text
    search queries.

    Cheap to instantiate — the heavy Client object is shared via
    _get_client() and created only once per process.
    """

    def __init__(
        self,
        model: str = EMBEDDING_MODEL,
        dimensions: Optional[int] = None,
    ) -> None:
        self.model      = model
        self.dimensions = dimensions
        self._client    = _get_client()

    def embed_chunks(self, chunks: List[dict]) -> List[List[float]]:
        """
        Embed pdf_parser-style chunks ({"text": ..., "metadata": {...}})
        as DOCUMENTS (search_document: prefix). Returns vectors in the
        same order as chunks.
        """
        texts = [c.get("text", "") for c in chunks]
        return self.embed_texts(texts)

    def embed_query(self, query: str) -> List[float]:
        """Embed a single search query (search_query: prefix)."""
        return self._embed_batched([query], prefix=QUERY_PREFIX)[0]

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Embed raw strings as DOCUMENTS (search_document: prefix)."""
        return self._embed_batched(texts, prefix=DOCUMENT_PREFIX)

    def _embed_batched(self, texts: List[str], prefix: str) -> List[List[float]]:
        """
        Truncate, prefix, and embed in batches of BATCH_SIZE.
        Returns a parallel list of vectors in the same order as texts.
        """
        if not texts:
            return []

        # Truncate oversized inputs once before looping over batches.
        truncated = [t[:MAX_INPUT_CHARS] if len(t) > MAX_INPUT_CHARS else t for t in texts]

        n_truncated = sum(1 for o, t in zip(texts, truncated) if len(o) > MAX_INPUT_CHARS)
        if n_truncated:
            logger.warning(
                "EmbeddingService: truncated %d/%d inputs to %d chars "
                "(model context limit guard)",
                n_truncated, len(texts), MAX_INPUT_CHARS,
            )

        prefixed = [f"{prefix}{t}" for t in truncated]
        vectors: List[List[float]] = []
        total   = len(prefixed)

        for start in range(0, total, BATCH_SIZE):
            batch = prefixed[start : start + BATCH_SIZE]
            try:
                kwargs: dict = {"model": self.model, "input": batch}
                if self.dimensions is not None:
                    kwargs["dimensions"] = self.dimensions
                response = self._client.embed(**kwargs)
            except Exception:
                logger.exception(
                    "EmbeddingService: batch %d-%d failed (model=%r) — "
                    "is Ollama running? (`ollama pull %s`)",
                    start, start + len(batch), self.model, self.model,
                )
                raise

            vectors.extend(response.embeddings)

            # Progress log for large ingestion jobs.
            if total > BATCH_SIZE:
                done = min(start + BATCH_SIZE, total)
                logger.info(
                    "EmbeddingService: embedded %d/%d texts", done, total
                )

        logger.info(
            "EmbeddingService: finished embedding %d texts with model %r",
            total, self.model,
        )
        return vectors