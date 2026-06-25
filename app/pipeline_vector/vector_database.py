
import os
import uuid
from functools import lru_cache
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.core.logger import logger

COLLECTION_NAME = os.environ.get("QDRANT_COLLECTION", "chatbot_rag_all")

# Must match EMBEDDING_SIZE used by the embedding service that produces
# the vectors passed into upsert_chunks() / search().
VECTOR_SIZE     = int(os.environ.get("EMBEDDING_SIZE", 768))
DISTANCE_METRIC = Distance.COSINE

# Upsert in batches to avoid large single-request memory spikes on Qdrant.
UPSERT_BATCH_SIZE = 64

# Payload fields that get a keyword index for fast filtering in search().
INDEXED_FIELDS: Dict[str, PayloadSchemaType] = {
    "source_file":   PayloadSchemaType.KEYWORD,
    "doc_id":        PayloadSchemaType.KEYWORD,
    "doc_type":      PayloadSchemaType.KEYWORD,
    "chunk_type":    PayloadSchemaType.KEYWORD,
    "page":          PayloadSchemaType.KEYWORD,
    "chunk_index":   PayloadSchemaType.KEYWORD,
    "section_title": PayloadSchemaType.KEYWORD,

    # Future retrieval improvements
    "section_id":    PayloadSchemaType.KEYWORD,
}


@lru_cache(maxsize=1)
def _get_client() -> QdrantClient:
    """
    Module-level singleton Qdrant client.
    Created once per process and reused by all VectorDatabase instances.
    """
    return QdrantClient(
        url=os.environ.get("QDRANT_URL", "http://localhost:6333"),
        api_key=os.environ.get("QDRANT_API_KEY") or None,
    )


class VectorDatabase:
    """
    Qdrant-backed vector store for ingested document/file chunks.

    Cheap to instantiate — the QdrantClient is shared via _get_client().
    """

    def __init__(self, collection_name: str = COLLECTION_NAME) -> None:
        self.collection_name = collection_name
        self._client         = _get_client()

    # ── Collection lifecycle ──────────────────────────────────

    def ensure_collection(self, recreate: bool = False) -> None:
        """
        Ensure the collection (and its payload indexes) exist.
        Pass recreate=True to drop and rebuild it (destructive).
        """
        exists = self._client.collection_exists(self.collection_name)

        if exists and recreate:
            logger.info("VectorDatabase: deleting collection %r", self.collection_name)
            self._client.delete_collection(self.collection_name)
            exists = False

        if not exists:
            logger.info("VectorDatabase: creating collection %r", self.collection_name)
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=DISTANCE_METRIC),
            )

            for field, schema in INDEXED_FIELDS.items():
                try:
                    self._client.create_payload_index(
                        collection_name=self.collection_name,
                        field_name=field,
                        field_schema=schema,
                    )
                except Exception as e:
                    logger.warning("VectorDatabase: skipping index on %r: %s", field, e)

    def collection_exists(self) -> bool:
        return self._client.collection_exists(self.collection_name)

    def count(self) -> int:
        result = self._client.count(collection_name=self.collection_name, exact=True)
        return result.count

    # ── Writes ────────────────────────────────────────────────

    def upsert_chunks(self, chunks: List[Dict[str, Any]], batch_size: int = UPSERT_BATCH_SIZE) -> int:
        """
        Upsert document/file chunks with their pre-computed embedding vectors.

        Each chunk dict should look like:
            {"text": str, "embedding": list[float], "metadata": {...}}
        Chunks missing an embedding are skipped.

        Splits into batches to avoid memory spikes on large ingestion
        jobs. Returns the total number of points written.
        """
        points: List[PointStruct] = []

        for chunk in chunks:
            embedding = chunk.get("embedding")
            if not embedding:
                continue

            metadata = chunk.get("metadata", {})

            chunk_id = chunk.get("id") or str(uuid.uuid4())
            points.append(
                PointStruct(
                    id=chunk["id"],
                    vector=embedding,
                    payload={"text": chunk.get("text", ""), **metadata},
                )
            )

        if not points:
            return 0

        total   = len(points)
        written = 0

        for start in range(0, total, batch_size):
            batch = points[start : start + batch_size]

            self._client.upsert(collection_name=self.collection_name, points=batch)
            written += len(batch)

            if total > batch_size:
                logger.info(
                    "VectorDatabase: upserted %d/%d points into %r",
                    written, total, self.collection_name,
                )

        logger.info(
            "VectorDatabase: finished upserting %d points into %r",
            written, self.collection_name,
        )
        return written

    # ── Reads ─────────────────────────────────────────────────

    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        **filters: Any,
    ) -> List[Dict[str, Any]]:
        """
        Similarity-search the collection for the closest document chunks,
        optionally filtered by exact payload field matches (e.g.
        search(vec, doc_type="manual")).

        Returns [...] ordered by descending similarity. Returns [] on
        error or missing collection so callers can treat "no results"
        uniformly.
        """
        try:
            if not self._client.collection_exists(self.collection_name):
                logger.warning(
                    "VectorDatabase: collection %r does not exist — "
                    "has ingestion been run?",
                    self.collection_name,
                )
                return []

            q_filter = self._build_filter(**filters)

            response = self._client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                limit=top_k,
                query_filter=q_filter,
                with_payload=True,
            )
        except Exception:
            logger.exception(
                "VectorDatabase: search failed on collection %r",
                self.collection_name,
            )
            return []

        results = []
        for point in response.points:
            payload  = point.payload or {}
            metadata = {k: v for k, v in payload.items() if k != "text"}
            score    = float(point.score)

            results.append(
                        {
                            "id":            str(point.id),
                            "score":         score,
                            "vector_score":  score,

                            "payload":       payload,
                            "content":       payload.get("text", ""),
                            "text":          payload.get("text", ""),
                            "metadata":      metadata,

                            "source_file":   payload.get("source_file"),
                            "doc_type":      payload.get("doc_type"),
                            "page":          payload.get("page"),
                            "chunk_index":   payload.get("chunk_index"),
                            "section_title": payload.get("section_title"),

                            # Future parent retrieval support
                            "section_id":    payload.get("section_id"),
                        }
                    )
        return results

    # ── Filter ────────────────────────────────────────────────

    def _build_filter(self, **kwargs: Any) -> Optional[Filter]:
        must = [
            FieldCondition(key=key, match=MatchValue(value=value))
            for key, value in kwargs.items()
            if value
        ]
        return Filter(must=must) if must else None

    # ── Scroll (paginated listing, no similarity search) ─────

    def scroll_chunks(self, limit: int = 100) -> List[Dict[str, Any]]:
        """List up to `limit` chunks without doing a similarity search."""
        points, _next_offset = self._client.scroll(
            collection_name=self.collection_name,
            limit=limit,
            with_payload=True,
        )

        return [
            {
                "id":          str(p.id),
                "text":        p.payload.get("text", ""),
                "source_file": p.payload.get("source_file"),
                "doc_type":    p.payload.get("doc_type"),
            }
            for p in points
        ]