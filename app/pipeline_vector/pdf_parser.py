import io
import os
import re
import uuid
from dataclasses import dataclass
from typing import List, Optional, Tuple

import pdfplumber
from pypdf import PdfReader

from app.core.logger import logger
from app.pipeline_vector.chunnking import split_text

try:
    import pytesseract
    from PIL import Image
    _OCR_AVAILABLE = True
except ImportError:
    pytesseract = None  # type: ignore
    Image = None        # type: ignore
    _OCR_AVAILABLE = False

if not _OCR_AVAILABLE:
    logger.warning(
        "pdf_parser: pytesseract/Pillow not installed — OCR is disabled. "
        "Text that exists only inside images (not the PDF's text layer) "
        "will NOT be extracted. Run: pip install pytesseract Pillow, and "
        "make sure the tesseract-ocr binary is installed on this host."
    )

# 1200 chars keeps most technical manual sections (heading + requirements
# + table + warnings) in one or two chunks instead of fragmenting them.
CHUNK_SIZE_CHARS    = 1200
CHUNK_OVERLAP_CHARS = 200

# pdfplumber sometimes detects 1-row "tables" that are just aligned
# text, not real tables — skip those.
MIN_TABLE_ROWS = 2

# Heuristic heading detector — intentionally restrictive to avoid
# false positives on content lines like "Minimum 200mm" or "Model SG5KTL".
# Matches:
#   - Numbered headings: "3 Unpacking and Storage", "5.1 AC Cable"
#   - ALL-CAPS short lines: "SAFETY INSTRUCTIONS", "OVERVIEW"
_NUMBERED_HEADING_RE = re.compile(
    r'^\s*\d+(?:\.\d+)*\s+[A-Z][A-Za-z0-9 /&\-]{1,55}[A-Za-z0-9]$'
)
_ALLCAPS_HEADING_RE = re.compile(
    r'^\s*[A-Z][A-Z0-9 /&\-]{2,40}[A-Z0-9]$'
)
_MAX_HEADING_WORDS = 8

# Running header/footer patterns to strip before section splitting.
# Matches lines that START WITH "user manual" (handles the common case
# where pypdf concatenates the running header with the section title on
# one line: "User Manual 3 Unpacking and Storage"), bare page numbers,
# and "Table of Contents".
#
# NOTE: the bare-page-number branch of this regex (`\d{1,4}\s*$`) is
# also what _extract_printed_page_number() below looks for — that
# function MUST run before this stripping happens, or the printed page
# number is gone before anything can read it.
_RUNNING_HEADER_RE = re.compile(
    r'^\s*(user manual\b|table of contents|\d{1,4}\s*$)',
    re.IGNORECASE,
)

# A bare line consisting of just a number — the same thing
# _RUNNING_HEADER_RE treats as footer/header noise, captured here
# *before* it gets stripped so we can recover the document's own
# printed page number (which is frequently NOT the same as the PDF's
# physical page index, e.g. when there's unnumbered front matter).
_PRINTED_PAGE_NUM_RE = re.compile(r'^\s*(\d{1,4})\s*$')


@dataclass
class ParsedDocument:
    chunks:       List[dict]
    doc_id:       str
    source_file:  str
    source_pages: int

@dataclass
class PageInfo:
    """
    One physical page's extracted content plus both ways of
    identifying "what page is this":

    - physical_page_num: 1-based index into the PDF's actual page
      list (page_idx + 1). Always correct, always present, but does
      NOT match what's printed on the page if the document has
      unnumbered front matter (cover, TOC, safety notices, etc).
    - printed_page_num: the page number found printed on the page
      itself (e.g. a footer reading "22"), if one was found. This is
      what a human reading the physical/PDF document would expect a
      citation to point to. None if no bare page-number line was
      found on this page (common on cover pages, section dividers).
    """
    text: str
    physical_page_num: int
    printed_page_num: Optional[int]


def _open_reader(pdf_path: str) -> PdfReader:
    """
    Open a PdfReader and transparently decrypt owner-encrypted PDFs
    (AES-encrypted with no user password).
    """
    reader = PdfReader(pdf_path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            logger.warning(
                "pdf_parser: PDF at %r is encrypted and could not be "
                "decrypted with an empty password — text may be incomplete",
                pdf_path,
            )
    return reader

def _ocr_page_images(page, page_num: int) -> str:
    """
    Run OCR over every embedded image on a page and return the
    recognized text, newline-joined. Returns "" if pytesseract/Pillow
    aren't installed.
    """
    if not _OCR_AVAILABLE:
        return ""

    try:
        images = list(page.images)
    except Exception:
        logger.exception(
            "pdf_parser: failed reading embedded images on page %d", page_num
        )
        return ""

    texts: List[str] = []
    for img in images:
        try:
            pil_img = Image.open(io.BytesIO(img.data))
            text = pytesseract.image_to_string(pil_img).strip()
            if text:
                texts.append(text)
        except Exception:
            logger.warning(
                "pdf_parser: OCR failed for an image on page %d (name=%r) "
                "— skipping that image",
                page_num, getattr(img, "name", "?"),
            )

    if texts:
        logger.info(
            "pdf_parser: OCR recognized text in %d/%d image(s) on page %d",
            len(texts), len(images), page_num,
        )
    return "\n".join(texts)

def _extract_printed_page_number(text: str) -> Optional[int]:
    """
    Look for a bare-number line — the same kind of line
    _RUNNING_HEADER_RE treats as footer/header noise — and return it
    as the page's own printed page number, if found.

    MUST be called before _strip_running_headers(), since that
    function deletes exactly these lines. Returns None if no such
    line is found (common on cover pages, section dividers, or pages
    using a numbering style other than plain digits, e.g. roman
    numerals — those are not handled here and fall back to physical
    indexing upstream).

    If a page has multiple bare-number lines (rare, but possible if a
    figure caption or table cell happens to be a single short number
    on its own line), the FIRST match is used — printed page numbers
    are conventionally in a header or footer, i.e. near the start or
    end of the extracted text, and the first match is the more common
    position (top-of-page header) for the manuals this was built
    against. If your documents number pages in a footer instead and
    this picks up the wrong number, search from the end of the text
    backwards instead.
    """
    for line in text.splitlines():
        m = _PRINTED_PAGE_NUM_RE.match(line)
        if m:
            return int(m.group(1))
    return None


def _strip_running_headers(text: str) -> str:
    """
    Remove lines that are running page headers or footers.

    Handles the common case where pypdf concatenates the printed
    running header with the section title on a single extracted line,
    e.g. "User Manual 3 Unpacking and Storage" — by matching any line
    that STARTS WITH "user manual" (not just an exact match), these
    combined lines are stripped before section splitting runs.

    Also removes bare page numbers (e.g. "20") and "Table of Contents"
    lines. Call _extract_printed_page_number() on the text BEFORE
    calling this, if you need the printed page number — this function
    deletes exactly the line that function looks for.
    """
    cleaned = []
    for line in text.splitlines():
        if _RUNNING_HEADER_RE.match(line):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def _table_to_markdown(table: List[List[Optional[str]]]) -> str:
    """
    Render a pdfplumber-extracted table (list of rows, each a list of
    cell strings or None) as a GitHub-flavored Markdown table.

    None cells (pdfplumber's representation of an empty cell) become
    empty strings. Newlines inside a cell (common when a cell wraps
    multiple lines in the original PDF) are flattened to a space so
    they don't break the Markdown row syntax.
    """
    def _clean_cell(cell: Optional[str]) -> str:
        if cell is None:
            return ""
        return " ".join(cell.replace("\n", " ").split())

    rows = [[_clean_cell(c) for c in row] for row in table]
    if not rows:
        return ""

    header, *body_rows = rows
    col_count = len(header)

    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * col_count) + " |",
    ]
    for row in body_rows:
        # Pad/truncate ragged rows so the Markdown table stays valid
        # even if pdfplumber returned a row with a different cell count.
        padded = (row + [""] * col_count)[:col_count]
        lines.append("| " + " | ".join(padded) + " |")

    return "\n".join(lines)


def _extract_page_tables_markdown(pdf_path: str, page_num_0_indexed: int) -> List[str]:
    """
    Extract tables from a single page via pdfplumber and render each
    as a Markdown table string. Returns [] if pdfplumber finds no
    tables on this page, or if pdfplumber itself fails to open/parse
    the page (a separate, more permissive library than pypdf — some
    PDFs that pypdf reads fine still trip up pdfplumber's layout
    analysis, so this is isolated per-page rather than failing the
    whole document).
    """
    try:
        with pdfplumber.open(pdf_path) as pdf:
            # FIX: this previously compared against len(pdf_path) — the
            # length of the file path STRING — instead of the number of
            # pages in the document. That made the bounds check
            # meaningless (comparing a page index to an unrelated
            # string length) rather than actually guarding against an
            # out-of-range page index.
            if page_num_0_indexed >= len(pdf.pages):
                return []
            page = pdf.pages[page_num_0_indexed]
            raw_tables = page.extract_tables()
    except Exception:
        logger.exception(
            "pdf_parser: pdfplumber failed extracting tables from page %d "
            "of %r — continuing with text-only extraction for this page",
            page_num_0_indexed + 1, pdf_path,
        )
        return []

    markdown_tables = []
    for table in raw_tables:
        if len(table) < MIN_TABLE_ROWS:
            continue
        md = _table_to_markdown(table)
        if md.strip():
            markdown_tables.append(md)

    return markdown_tables


def _extract_pages(pdf_path: str) -> List[PageInfo]:
    """
    Extract every page's text (+ OCR + tables) and BOTH page-numbering
    schemes (physical index and printed-on-the-page number, if any).

    Materializes all pages so parse_pdf() can do non-overlapping
    page-pair merging while still knowing, per physical page, what
    that page's own printed number is.
    """
    reader = _open_reader(pdf_path)
    pages: List[PageInfo] = []

    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception:
            logger.exception("pdf_parser: failed to extract text from page %d", i)
            text = ""

        ocr_text = _ocr_page_images(page, page_num=i + 1)
        if ocr_text:
            text = f"{text}\n{ocr_text}" if text else ocr_text

        # MUST happen before _strip_running_headers() — that function
        # deletes the exact bare-number line this is looking for.
        printed_page_num = _extract_printed_page_number(text)

        text = _strip_running_headers(text)

        # Tables are extracted and rendered as Markdown BEFORE the
        # whitespace-collapse below runs — that regex collapses the
        # multi-space column gaps that are the only thing carrying
        # table structure in pypdf's flat text extraction, so by the
        # time it runs, any table content needs to already be in a
        # form (Markdown "|" syntax) that survives whitespace collapse
        # intact rather than depending on the whitespace itself.
        table_markdowns = _extract_page_tables_markdown(pdf_path, page_num_0_indexed=i)
        if table_markdowns:
            text = text + "\n\n" + "\n\n".join(table_markdowns)
            logger.info(
                "pdf_parser: extracted %d table(s) from page %d of %r",
                len(table_markdowns), i + 1, pdf_path,
            )

        # Normalize whitespace: collapse triple+ newlines into double,
        # and double+ spaces into single. Raw PDF extraction often
        # leaves huge gaps from tables/columns/headers, wasting the
        # chunk-size budget on air instead of content. Markdown tables
        # use single spaces and "|" delimiters already, so they pass
        # through this step unaffected.
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = re.sub(r' {2,}', ' ', text)

        pages.append(
            PageInfo(
                text=text,
                physical_page_num=i + 1,
                printed_page_num=printed_page_num,
            )
        )

    return pages


def extract_text_by_page(pdf_path: str) -> List[str]:
    """
    Return per-page text strings (kept for callers that just want raw
    text, without chunking, section splitting, or page-number
    metadata). Existing callers of this function are unaffected by
    the printed-page-number work above — this still returns a flat
    List[str], same as before.
    """
    return [p.text for p in _extract_pages(pdf_path)]


def _is_toc_chunk(text: str) -> bool:
    """
    Return True if this chunk looks like a table of contents page —
    lots of dotted leaders (e.g. "5.5 AC Cable Connection............43").

    Detection: 3+ runs of 4+ consecutive dots, OR dotted-line ratio
    >= 40% of non-empty lines.
    """
    dot_runs = len(re.findall(r'\.{4,}', text))
    if dot_runs >= 3:
        return True
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return False
    return (dot_runs / len(lines)) >= 0.4


def parse_pdf(pdf_path: str, doc_id: Optional[str] = None) -> ParsedDocument:
    """
    Main entry point. Extracts all page texts, then processes pages in
    non-overlapping pairs (pages 0+1, then 2+3, then 4+5 ...) so:
      - Content that spans a page boundary stays in one chunk.
      - Each page appears in exactly one merged block (no duplicates).

    The sliding-window approach (step=1, each page merged with the
    next) was replaced because it caused every page's content to appear
    in two merged blocks, producing duplicate chunks and garbage
    "heading A + heading B" noise chunks that dominated retrieval.

    Each merged block is split into heading-aware sections, then each
    section body is chunked by chunnking.split_text(). TOC chunks are
    filtered before storage.

    PAGE NUMBER ATTRIBUTION (fixed in this revision — see the two bugs
    this replaces):

      Bug 1 — every chunk in a merged pair was always stamped with the
      pair's FIRST physical page, even when the chunk's actual content
      came from the second page. Fixed: each section's body text is
      located within the merged block by character offset, and
      attributed to whichever physical page (first or second of the
      pair) that offset actually falls in.

      Bug 2 — page numbers were the PDF's physical page index, which
      does not match the document's own printed page numbers whenever
      there's unnumbered front matter (cover page, TOC, safety
      notices, revision history, etc). A document with 50 pages of
      front matter before its own "page 1" would have physical page 73
      labeled as printed page 73, when the page itself says "22" in
      its footer/header — a citation pointing a user to "page 73" when
      they're holding a document that prints "22" on that same page.
      Fixed: each page's own printed page number (captured by
      _extract_printed_page_number() before running header/footer
      stripping deletes it) is used in chunk metadata whenever it was
      found, falling back to the physical index only for pages with no
      detected printed number (e.g. a cover page).

    The chunk metadata's "page" field is therefore the document's OWN
    printed page number when available, not necessarily the physical
    PDF page index — this is what should be shown to a user as a
    citation, since it's what they'll see if they open the physical/
    PDF document and look at that page.
    """
    source_file = os.path.basename(pdf_path)
    doc_id = doc_id or str(uuid.uuid4())

    all_pages = _extract_pages(pdf_path)
    page_count = len(all_pages)

    chunks: List[dict] = []
    chunk_index = 0
    toc_skipped = 0

    def _display_page_num(p: PageInfo) -> int:
        """Printed page number if we found one on this page, else
        fall back to the physical PDF page index."""
        return p.printed_page_num if p.printed_page_num is not None else p.physical_page_num

    # Non-overlapping pairs: (0,1), (2,3), (4,5) ...
    # Each page appears in exactly one merged block.
    for page_idx in range(0, len(all_pages), 2):
        page_a = all_pages[page_idx]
        page_a_num = _display_page_num(page_a)

        if page_idx + 1 < len(all_pages):
            page_b = all_pages[page_idx + 1]
            page_b_num = _display_page_num(page_b)
            merged_text = page_a.text + "\n" + page_b.text
            # Character offset in merged_text where page B's content
            # begins — used below to figure out which physical page a
            # given section's body text actually starts in, instead of
            # always defaulting to page A (the first page of the pair).
            page_b_offset: Optional[int] = len(page_a.text) + 1  # +1 for the "\n" joiner
        else:
            page_b = None
            page_b_num = None
            page_b_offset = None
            merged_text = page_a.text

        for heading, body in _split_into_sections(merged_text):
            # Attribute this section to whichever physical page its
            # body text actually starts in, rather than always using
            # the pair's first page. A section that straddles the
            # boundary (starts on page A, continues into page B) is
            # attributed to its STARTING page — the page a user would
            # intuitively open to first when looking for this content.
            body_offset = merged_text.find(body)
            if page_b_offset is not None and body_offset >= page_b_offset:
                section_page_num = page_b_num
            else:
                section_page_num = page_a_num

            for chunk_text_value in split_text(
                body,
                chunk_size=CHUNK_SIZE_CHARS,
                chunk_overlap=CHUNK_OVERLAP_CHARS,
            ):
                embed_text = (
                    f"{heading}\n{chunk_text_value}" if heading else chunk_text_value
                )

                if _is_toc_chunk(embed_text):
                    logger.debug(
                        "pdf_parser: skipping TOC chunk on page %s", section_page_num
                    )
                    toc_skipped += 1
                    continue
                chunk_id = f"{doc_id}_{chunk_index}"
                chunks.append(
                    {    
                        "id":chunk_id,
                        "text": embed_text,
                        "metadata": {
                            "source_file":   source_file,
                            "doc_id":        doc_id,
                            "doc_type":      "pdf",
                            "chunk_type":    "pdf_chunk",
                            "page":          section_page_num,
                            "chunk_index":   chunk_index,
                            "section_title": heading,
                            "section_id":f"{doc_id}_{heading}",
                            "previous_chunk": chunk_index - 1,
                            "next_chunk":chunk_index + 1,
                        },
                    }
                )
                chunk_index += 1

    if toc_skipped:
        logger.info(
            "pdf_parser: skipped %d TOC/index chunk(s) from %r",
            toc_skipped, pdf_path,
        )

    if not chunks:
        logger.warning(
            "pdf_parser: %r produced 0 chunks — empty, scanned-image-only, "
            "or unreadable PDF?",
            pdf_path,
        )
    else:
        logger.info(
            "pdf_parser: extracted %d chunks from %d pages of %r (doc_id=%s)",
            len(chunks), page_count, pdf_path, doc_id,
        )

    return ParsedDocument(
        chunks=chunks,
        doc_id=doc_id,
        source_file=source_file,
        source_pages=page_count,
    )

# ── Heading-aware section splitting ──────────────────────────────

def _looks_like_heading(line: str) -> bool:
    """
    True if `line` looks like a section heading. Intentionally
    restrictive to avoid false positives on short content lines
    (e.g. "Minimum 200mm", "Model SG5KTL", "DC Switch Off") which
    would over-fragment content into tiny, context-poor chunks.

    Accepts:
      - Numbered headings: "3 Unpacking and Storage", "5.1 AC Cable"
      - ALL-CAPS lines: "SAFETY INSTRUCTIONS", "OVERVIEW"
    """
    stripped = line.strip()
    if not stripped:
        return False
    word_count = len(stripped.split())
    if word_count > _MAX_HEADING_WORDS or word_count < 2:
        return False
    # Reject lines ending in sentence punctuation — those are content.
    if stripped[-1] in '.!?:;,':
        return False
    return bool(
        _NUMBERED_HEADING_RE.match(stripped)
        or _ALLCAPS_HEADING_RE.match(stripped)
    )


def _split_into_sections(text: str) -> List[Tuple[Optional[str], str]]:
    """
    Split page text into (heading, body) pairs so a heading and its
    body content end up in the same chunk before chunking runs.

    Text before the first heading → (None, body).
    Consecutive headings with no body → later heading replaces earlier.
    No headings detected → [(None, text)] (full block as one section).
    """
    sections: List[Tuple[Optional[str], str]] = []
    current_heading: Optional[str] = None
    current_body: List[str] = []

    def _flush() -> None:
        body = "\n".join(current_body).strip()
        if body:
            sections.append((current_heading, body))

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if _looks_like_heading(line):
            if not current_body:
                current_heading = line
                continue
            _flush()
            current_heading = line
            current_body = []
        else:
            current_body.append(raw_line)

    _flush()
    return sections or [(None, text)]