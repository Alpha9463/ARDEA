"""Deterministic citation verification — ARDEA's anti-hallucination guarantee.

A mapping may only be exported if the model's quoted ``verbatim_excerpt`` can be
located in the *real* source document text. This is a deterministic post-hoc
check (no LLM), so it cannot be talked around by prompting. It is tolerant of
benign noise (whitespace runs, smart quotes, en/em dashes) but never of
paraphrase: if the words are not there, the mapping is rejected.

The verifier also *canonicalises* the citation — it rewrites the excerpt and
char offsets to the exact substring found in the source, so the exported snippet
is the document's own text, not the model's possibly-reformatted copy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_QUOTES = "\"'“”‘’«»"  # " ' “ ” ‘ ’ « »
_DASHES = "-‐‑‒–—−"  # - ‐ ‑ ‒ – — −
_QUOTE_CLASS = f"[{re.escape(_QUOTES)}]"
_DASH_CLASS = f"[{re.escape(_DASHES)}]"

# Minimum sensible excerpt length; shorter "quotes" are too weak to audit.
MIN_EXCERPT_CHARS = 12


@dataclass(frozen=True)
class VerificationOutcome:
    """Result of verifying one excerpt against a source document."""

    ok: bool
    char_start: int | None = None
    char_end: int | None = None
    canonical_excerpt: str | None = None
    reason: str = ""


def _token_pattern(token: str) -> str:
    """Build a regex for one whitespace-delimited token, tolerant of quote/dash variants."""
    parts: list[str] = []
    for ch in token:
        if ch in _QUOTES:
            parts.append(_QUOTE_CLASS)
        elif ch in _DASHES:
            parts.append(_DASH_CLASS)
        else:
            parts.append(re.escape(ch))
    return "".join(parts)


def find_span(excerpt: str, source: str) -> tuple[int, int] | None:
    """Locate ``excerpt`` in ``source`` and return real (start, end) char offsets.

    Tries an exact substring match first, then a whitespace/punctuation-tolerant
    regex search against the *original* source (so offsets stay real). Returns
    ``None`` when the words cannot be found — the signal to reject.
    """
    excerpt = excerpt.strip()
    if not excerpt:
        return None

    exact = source.find(excerpt)
    if exact != -1:
        return exact, exact + len(excerpt)

    tokens = excerpt.split()
    if not tokens:
        return None
    pattern = r"\s+".join(_token_pattern(t) for t in tokens)
    match = re.search(pattern, source)
    if match is None:
        return None
    return match.start(), match.end()


def verify_excerpt(excerpt: str, source: str) -> VerificationOutcome:
    """Verify and canonicalise a single excerpt against the source text."""
    if len(excerpt.strip()) < MIN_EXCERPT_CHARS:
        return VerificationOutcome(ok=False, reason="excerpt_too_short")
    span = find_span(excerpt, source)
    if span is None:
        return VerificationOutcome(ok=False, reason="excerpt_not_found_in_source")
    start, end = span
    return VerificationOutcome(
        ok=True,
        char_start=start,
        char_end=end,
        canonical_excerpt=source[start:end],
    )
