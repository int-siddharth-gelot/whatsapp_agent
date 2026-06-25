"""
app/helper/date_utils.py

Date parsing helpers — pure functions, no I/O.
"""

import re
from datetime import date, datetime


def _parse_date(raw: str) -> date | None:
    """Try multiple date formats; return a date object or None."""
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


_RANGE_RE = re.compile(
    r"(\d{1,4}[-/]\d{1,2}[-/]\d{2,4})"
    r"\s*(?:to|TO|→|-|–|—)\s*"
    r"(\d{1,4}[-/]\d{1,2}[-/]\d{2,4})",
)


def _parse_date_range(raw: str) -> tuple[date, date] | None:
    """
    Parse a one-shot date-range string like "01-06-2026 to 15-06-2026".
    Returns (start_date, end_date) on success, None otherwise.
    """
    m = _RANGE_RE.search(raw.strip())
    if not m:
        return None
    start = _parse_date(m.group(1))
    end   = _parse_date(m.group(2))
    if start and end:
        return start, end
    return None
