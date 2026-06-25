import re
from typing import Optional

DEFAULT_CHUNK_SIZE    = 512
DEFAULT_CHUNK_OVERLAP = 80

# Tried in order: paragraph, line, sentence-ish, clause-ish, word,
# then "" (character-level hard split) as the last resort.
_SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", "; ", ", ", " ", ""]


def split_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    separators: Optional[list[str]] = None,
) -> list[str]:
    """
    Recursively split `text` into chunks of at most `chunk_size`
    characters, with `chunk_overlap` characters of overlap between
    consecutive chunks, preferring to break on the coarsest separator
    that actually appears in the text (paragraph, then line, then
    sentence, ...) before falling back to a character-level hard
    split.

    Returns [] for empty/whitespace-only input.
    """
    if chunk_overlap >= chunk_size:
        raise ValueError(
            f"chunk_overlap ({chunk_overlap}) must be smaller than "
            f"chunk_size ({chunk_size}) — otherwise chunks never "
            f"advance through the text."
        )
    seps = separators if separators is not None else _SEPARATORS
    return _split_text(text, chunk_size, chunk_overlap, seps)


def _split_text(
    text: str,
    chunk_size: int,
    chunk_overlap: int,
    separators: list[str],
) -> list[str]:
    # If text already fits, return as-is.
    if len(text) <= chunk_size:
        return [text.strip()] if text.strip() else []

    # Find the finest-available separator (in the given priority
    # order) that actually splits this text.
    chosen_sep = ""
    remaining_seps = separators
    for idx, sep in enumerate(separators):
        if sep and sep in text:
            chosen_sep = sep
            remaining_seps = separators[idx + 1 :]
            break

    if not chosen_sep:
        # Hard split — no separator worked (e.g. one giant unbroken
        # token). Step by (chunk_size - overlap) like every other
        # path so overlap is preserved here too, instead of slicing
        # edge-to-edge with zero shared content between chunks.
        return _hard_split(text, chunk_size, chunk_overlap)

    parts = text.split(chosen_sep)

    # Merge parts back into chunks respecting chunk_size, carrying
    # `chunk_overlap` characters of *real* text (rejoined with the
    # separator that was actually there) into the next chunk.
    chunks: list[str] = []
    current = ""

    for part in parts:
        candidate = f"{current}{chosen_sep}{part}" if current else part

        if len(candidate) <= chunk_size:
            current = candidate
            continue

        if current:
            chunks.append(current.strip())

        if len(part) > chunk_size:
            # This single part is still too big on its own — recurse
            # with the remaining, finer separators.
            sub_chunks = _split_text(part, chunk_size, chunk_overlap, remaining_seps)
            chunks.extend(sub_chunks)
            if sub_chunks and chunk_overlap:
                # Carry overlap from the last sub-chunk forward, using
                # the *same* separator we split this level on (we're
                # about to rejoin it with the next `part` from this
                # level, not from the sub-split).
                current = sub_chunks[-1][-chunk_overlap:]
            else:
                current = ""
        else:
            # Start a new chunk, carrying `chunk_overlap` characters
            # from the previous chunk forward, rejoined with the same
            # separator that was actually between them in the source
            # text (instead of a hardcoded space that silently merges
            # "...paragraph." + "Next sentence..." into one run-on).
            # Trim to nearest word boundary so overlap doesn't start
            # mid-word (broken tokens degrade embedding quality).
            if current and chunk_overlap:
                raw_overlap = current[-chunk_overlap:]
                # If we sliced mid-word, skip to the first space
                space_pos = raw_overlap.find(" ")
                overlap_text = raw_overlap[space_pos + 1:] if space_pos != -1 else raw_overlap
            else:
                overlap_text = ""
            current = f"{overlap_text}{chosen_sep}{part}" if overlap_text else part

    if current.strip():
        chunks.append(current.strip())

    return [c for c in chunks if c.strip()]

def _hard_split(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """
    Character-level split with overlap, used only when no separator
    in the list matched at all. Steps by (chunk_size - chunk_overlap)
    so consecutive chunks share `chunk_overlap` characters, same as
    every separator-based path above.
    """
    step = max(chunk_size - chunk_overlap, 1)
    chunks = []
    for start in range(0, len(text), step):
        piece = text[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= len(text):
            break
    return chunks

# ── Page/chunk-dict level helpers ────────────────────────────────
# Kept for callers that want to chunk a list of {"text", ...} page
# dicts directly (e.g. ad-hoc scripts, tests) rather than going
# through pdf_parser.py's per-section integration.

def chunk_pages(
    pages: list[dict],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[dict]:
    """
    Chunk a list of {"text": str, "page": int, "source": str,
    "doc_type": str} page dicts into flat chunk dicts. Standalone
    convenience wrapper — pdf_parser.py does NOT use this path (it
    calls split_text() per-section instead, so it can keep its own
    page/section_title/doc_id metadata). This is for callers that just
    have raw page text and want simple chunks with no section
    awareness.
    """
    all_chunks: list[dict] = []
    global_idx = 0

    for page in pages:
        raw_text: str = page["text"]
        raw_text = re.sub(r"\n{3,}", "\n\n", raw_text)
        raw_text = re.sub(r" {2,}", " ", raw_text)

        for split in split_text(raw_text, chunk_size, chunk_overlap):
            all_chunks.append(
                {
                    "text":        split,
                    "chunk_index": global_idx,
                    "page":        page.get("page", 1),
                    "source":      page.get("source", "unknown"),
                    "doc_type":    page.get("doc_type", "unknown"),
                    "char_count":  len(split),
                }
            )
            global_idx += 1
    return all_chunks

def chunk_text(
    text: str,
    source: str = "inline",
    doc_type: str = "unknown",
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[dict]:
    """Convenience wrapper for chunking a single string. See chunk_pages()."""
    fake_page = {"text": text, "page": 1, "source": source, "doc_type": doc_type}
    return chunk_pages([fake_page], chunk_size, chunk_overlap)