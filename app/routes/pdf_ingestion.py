import os
import re

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.logger import logger
from app.pipeline_vector.ingestion import ingest_pdf

router = APIRouter(prefix="/faq", tags=["faq-ingestion"])

_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename(name: str) -> str:
    """
    Turn a client-supplied filename into something safe to use as the
    actual on-disk filename:
      - os.path.basename() strips any directory components, so a name
        like "../../etc/passwd.pdf" or "a/b.pdf" can't escape
        FAQ_UPLOADS_DIR or overwrite an unrelated path.
      - Anything that isn't alphanumeric / "." / "-" / "_" is replaced
        with "_" (spaces, unicode oddities, etc.).
      - The extension is always forced to ".pdf" regardless of what
        the client sent, since this endpoint only ever accepts PDFs.
    """
    name = os.path.basename(name or "").strip()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = _UNSAFE_FILENAME_CHARS.sub("_", stem).strip("._")
    return f"{stem or 'upload'}.pdf"


def _unique_dest_path(directory: str, filename: str) -> str:
    """
    Build a path under `directory` for `filename`. If a file with
    that name already exists, append a numeric suffix (file_1.pdf,
    file_2.pdf, ...) instead of overwriting it, so two uploads with
    the same original name both get kept.
    """
    stem, ext = os.path.splitext(filename)
    candidate = filename
    n = 1
    while os.path.exists(os.path.join(directory, candidate)):
        candidate = f"{stem}_{n}{ext}"
        n += 1
    return os.path.join(directory, candidate)


class IngestPathRequest(BaseModel):
    """Body for ingesting a PDF that's already on the server's disk."""
    pdf_path: str = Field(..., description="Absolute or relative path to the PDF on disk")
    original_filename: str | None = Field(
        default=None,
        description=(
            "Human-readable filename to record as the source, useful "
            "when pdf_path itself isn't a meaningful name (e.g. a "
            "temp file or uuid-based path). Defaults to the basename "
            "of pdf_path."
        ),
    )
    recreate: bool = Field(
        default=False,
        description=(
            "If true, drop and recreate the Qdrant collection before "
            "ingesting (destructive — wipes existing FAQ content first)"
        ),
    )

class IngestResponse(BaseModel):
    pdf_path: str
    source_filename: str
    doc_id: str
    source_pages: int
    chunks_written: int
    bm25_entries_indexed: int

def _run_ingestion(pdf_path: str, recreate: bool, original_name: str | None = None) -> IngestResponse:
    """Shared call-and-translate-errors logic for both endpoints."""
    if not os.path.isfile(pdf_path):
        raise HTTPException(status_code=404, detail=f"PDF not found: {pdf_path}")

    # The on-disk path may be a random uuid-based filename (uploads
    # are saved that way to avoid trusting client-supplied names) —
    # fall back to its basename only if no human-readable name was
    # actually provided by the caller.
    source_filename = original_name or os.path.basename(pdf_path)

    try:
        result = ingest_pdf(pdf_path, recreate=recreate, original_filename=source_filename)
    except Exception:
        logger.exception("faq_ingestion route: ingest_pdf failed for %r", pdf_path)
        raise HTTPException(
            status_code=500,
            detail="Failed to ingest PDF — check server logs for details.",
        )

    # Assumes result is a dict; if it's an object with missing attributes,
    # getattr() handles a safe fallback string.
    if isinstance(result, dict):
        return IngestResponse(
            pdf_path=result.get("pdf_path", pdf_path),
            source_filename=result.get("source_filename", source_filename),
            doc_id=result.get("doc_id", ""),
            source_pages=result.get("source_pages", 0),
            chunks_written=result.get("chunks_written", 0),
            bm25_entries_indexed=result.get("bm25_entries_indexed", 0),
        )
    else:
        return IngestResponse(
            pdf_path=getattr(result, "pdf_path", pdf_path),
            source_filename=getattr(result, "source_filename", source_filename),
            doc_id=getattr(result, "doc_id", ""),
            source_pages=getattr(result, "source_pages", 0),
            chunks_written=getattr(result, "chunks_written", 0),
            bm25_entries_indexed=getattr(result, "bm25_entries_indexed", 0),
        )

@router.post("/ingest/upload", response_model=IngestResponse)
async def ingest_uploaded_pdf(
    file: UploadFile = File(..., description="FAQ PDF to ingest"),
    recreate: bool = Form(
        default=False,
        description="Drop and recreate the collection before ingesting",
    ),
) -> IngestResponse:
    """
    Upload a FAQ PDF directly (multipart/form-data) and ingest it.

    curl example:
        curl -X POST http://localhost:8000/faq/ingest/upload \\
            -F "file=@/path/to/faqs.pdf" \\
            -F "recreate=false"
    """
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(
            status_code=400,
            detail=f"Expected a PDF file, got content-type {file.content_type!r}",
        )

    # Read in one shot and enforce the size cap before writing anything
    # to disk — UploadFile doesn't expose size up front.
    contents = await file.read()
    if len(contents) > settings.FAQ_UPLOAD_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File too large ({len(contents)} bytes); limit is "
                f"{settings.FAQ_UPLOAD_MAX_BYTES} bytes"
            ),
        )
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    # Save under the original filename (sanitized against path
    # traversal / unsafe characters) instead of a random uuid, so the
    # folder mirrors what was actually uploaded. If a file with that
    # name already exists, a numeric suffix is appended rather than
    # overwriting it.
    safe_name = _safe_filename(file.filename)
    dest_path = _unique_dest_path(settings.FAQ_UPLOADS_DIR, safe_name)
    try:
        with open(dest_path, "wb") as f:
            f.write(contents)
    except OSError:
        logger.exception("faq_ingestion route: failed writing upload to %r", dest_path)
        raise HTTPException(status_code=500, detail="Failed to save uploaded file")

    logger.info(
        "faq_ingestion route: saved upload %r (%d bytes) to %r",
        file.filename, len(contents), dest_path,
    )

    return _run_ingestion(dest_path, recreate, original_name=file.filename)


@router.post("/ingest/path", response_model=IngestResponse)
async def ingest_pdf_from_path(body: IngestPathRequest) -> IngestResponse:
    """
    Ingest a FAQ PDF that's already sitting on the server's disk —
    e.g. dropped there by another process, or a path under
    settings.FAQ_UPLOADS_DIR from a prior upload.

    curl example:
        curl -X POST http://localhost:8000/faq/ingest/path \\
            -H "Content-Type: application/json" \\
            -d '{"pdf_path": "/srv/app/faq_uploads/faqs.pdf", "recreate": false}'
    """
    return _run_ingestion(body.pdf_path, body.recreate, original_name=body.original_filename)