"""PDF text with exact locators (page + line), cached per file hash."""
from __future__ import annotations

import functools
import hashlib
from pathlib import Path


@functools.lru_cache(maxsize=256)
def _pages_cached(path: str, digest: str) -> tuple[tuple[str, ...], ...]:
    import pdfplumber

    out = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            out.append(tuple((page.extract_text() or "").splitlines()))
    return tuple(out)


def pages(path: Path) -> tuple[tuple[str, ...], ...]:
    """Lines per page. Page and line numbers in locators are 1-based."""
    data = Path(path).read_bytes()
    return _pages_cached(str(path), hashlib.sha256(data).hexdigest())


def money_p(s: str) -> int:
    """'£1,234.56' | '-1234.56' | '-£12.40' -> pence (int). Exact, no floats."""
    s = s.strip().replace("£", "").replace(",", "")
    neg = s.startswith("-")
    s = s.lstrip("-+")
    pounds, _, pence = s.partition(".")
    value = int(pounds or "0") * 100 + int((pence + "00")[:2])
    return -value if neg else value


def fmt_p(p: int) -> str:
    sign = "-" if p < 0 else ""
    p = abs(p)
    return f"{sign}£{p // 100:,}.{p % 100:02d}"
