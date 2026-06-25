
import argparse
import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from app.core.logger import logger
from app.pipeline_vector.bm25 import BM25Index
from app.pipeline_vector.embedding import EmbeddingService
from app.pipeline_vector.pdf_parser import parse_pdf
from app.pipeline_vector.vector_database import VectorDatabase


@dataclass
class IngestionResult:
    pdf_path:             str
    doc_id:                str
    source_filename:       str
    source_pages:          int
    chunks_written:        int
    bm25_entries_indexed:  int

# ── Singleton service accessors ──────────────────────────────────
# Each is created once per process and reused on every ingest_pdf()
# call, eliminating repeated TCP handshakes to Qdrant and Ollama.

@lru_cache(maxsize=1)
def _get_vector_db() -> VectorDatabase:
    return VectorDatabase()

@lru_cache(maxsize=1)
def _get_embedding_service() -> EmbeddingService:
    return EmbeddingService()

@lru_cache(maxsize=1)
def _get_bm25(vector_db: VectorDatabase) -> BM25Index:
    return BM25Index(vector_db)

def ingest_pdf(
    pdf_path: str,
    doc_id:            Optional[str]            = None,
    recreate:          bool                     = False,
    original_filename: Optional[str]            = None,
    vector_db:         Optional[VectorDatabase]  = None,
    embedding_service: Optional[EmbeddingService] = None,
    bm25_index:        Optional[BM25Index]        = None,
) -> IngestionResult:
    """
    Parse any PDF, embed its chunks, upsert into Qdrant, rebuild BM25.

    Services default to module-level singletons (created once, reused).
    Pass explicit instances to override (e.g. in tests).

    doc_id: pass an explicit id to control/reuse it (e.g. re-ingesting
    the same uploaded file under the same id). Otherwise a fresh uuid4
    is generated per call.

    original_filename: the human-readable name the PDF had before it
    was saved to disk (e.g. the client-supplied upload filename, as
    opposed to a random uuid-based on-disk path). Stored on the
    returned result and stamped onto every chunk's
    metadata["source_filename"], so downstream retrieval/citations can
    reference the real filename instead of the on-disk path. Falls
    back to os.path.basename(pdf_path) if not given.

    recreate=True: drop and recreate the Qdrant collection first
    (destructive — wipes ALL previously ingested PDFs, not just this
    one).
    recreate=False (default): add alongside existing content (may
    produce duplicate chunks if the same PDF is re-ingested without a
    stable doc_id + your own dedup/delete-by-doc_id step first).

    Raises on parse / embed / upsert failure — callers should catch
    and convert to a user-facing error.
    """
    db         = vector_db         or _get_vector_db()
    embeddings = embedding_service or _get_embedding_service()
    bm25       = bm25_index        or _get_bm25(db)

    source_filename = original_filename or os.path.basename(pdf_path)

    # Fail fast on collection config issues before spending time embedding.
    db.ensure_collection(recreate=recreate)

    logger.info(
        "ingestion: parsing %r (source_filename=%r)", pdf_path, source_filename
    )
    parsed = parse_pdf(pdf_path, doc_id=doc_id)

    if not parsed.chunks:
        logger.warning(
            "ingestion: %r produced 0 chunks — is the PDF empty, "
            "scanned-image-only, or unreadable?",
            pdf_path,
        )
        return IngestionResult(
            pdf_path=pdf_path,
            doc_id=parsed.doc_id,
            source_filename=source_filename,
            source_pages=parsed.source_pages,
            chunks_written=0,
            bm25_entries_indexed=0,
        )

    # Stamp the human-readable filename onto every chunk's metadata
    # before embedding/upsert, so it's stored alongside the vector and
    # can be surfaced later (e.g. "according to faqs.pdf") instead of
    # only ever having the random on-disk path available.
    for chunk in parsed.chunks:
        chunk.setdefault("metadata", {})["source_filename"] = source_filename

    logger.info(
        "ingestion: embedding %d chunks from %r (doc_id=%s)",
        len(parsed.chunks), pdf_path, parsed.doc_id,
    )
    vectors = embeddings.embed_chunks(parsed.chunks)

    for chunk, vector in zip(parsed.chunks, vectors):
        chunk["embedding"] = vector

    written = db.upsert_chunks(parsed.chunks)

    logger.info("ingestion: rebuilding BM25 index after upsert")
    bm25_count = bm25.build()

    logger.info(
        "ingestion: done — %d chunks written, %d in BM25, "
        "%d total points in collection",
        written, bm25_count, db.count(),
    )

    return IngestionResult(
        pdf_path=pdf_path,
        doc_id=parsed.doc_id,
        source_filename=source_filename,
        source_pages=parsed.source_pages,
        chunks_written=written,
        bm25_entries_indexed=bm25_count,
    )

def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest any PDF into the vector + BM25 knowledge base."
    )
    parser.add_argument("pdf_path", help="Path to the PDF to ingest")
    parser.add_argument(
        "--original-filename",
        default=None,
        help=(
            "Human-readable filename to record as the source "
            "(defaults to the basename of pdf_path)"
        ),
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Drop and recreate the Qdrant collection first (destructive — wipes ALL ingested PDFs)",
    )
    args = parser.parse_args()

    try:
        result = ingest_pdf(
            args.pdf_path,
            recreate=args.recreate,
            original_filename=args.original_filename,
        )
    except Exception:
        logger.exception("ingestion: failed for %r", args.pdf_path)
        sys.exit(1)

    print(
        f"Ingested {result.chunks_written} chunks "
        f"(doc_id={result.doc_id}, source_filename={result.source_filename}, "
        f"pages={result.source_pages}) "
        f"from {result.pdf_path}\n"
        f"BM25 index rebuilt with {result.bm25_entries_indexed} chunks."
    )

if __name__ == "__main__":
    _main()