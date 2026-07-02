"""Foreign-calendar date normalisation (#51) — Buddhist Era (B.E.) → CE.

Thai statutes are dated in the Buddhist Era: the Personal Data Protection Act
"B.E. 2562" is the 2019 CE law. RDTII compares timeframes across economies, so a
B.E. year left unconverted would sort ~543 years in the future and make Thailand's
`last_amended` incomparable with everyone else's. This module converts B.E. years
to CE deterministically (CE = B.E. − 543) and rewrites them in free text, keeping
the original in parentheses so the citation stays faithful to the source. Pure.
"""

from __future__ import annotations

import re

_BE_OFFSET = 543  # Buddhist Era = CE + 543

# "B.E. 2562" / "B.E.2562" / "BE 2562" and the Thai "พ.ศ. 2562" / "พ.ศ.2562".
# CASE-SENSITIVE on the Latin branch (no re.I): formal Thai citations always write
# an uppercase "B.E.", and matching case-insensitively would let the ordinary
# English word "be" before a year ("...to be 2024") be mistaken for a B.E. marker
# and rewritten with the −543 offset. The Thai script branch is inherently caseless.
_BE_RE = re.compile(r"\b(?:B\.?\s*E\.?|พ\.?\s*ศ\.?)\s*(2[0-9]{3})\b")


def be_year_to_ce(be_year: int) -> int:
    """Convert a Buddhist-Era year to the Common Era (CE = B.E. − 543)."""
    return be_year - _BE_OFFSET


def parse_be_year(text: str) -> int | None:
    """The FIRST Buddhist-Era year in ``text`` as CE, or None if there is none.

    'Personal Data Protection Act B.E. 2562' -> 2019."""
    m = _BE_RE.search(text or "")
    return be_year_to_ce(int(m.group(1))) if m else None


def normalize_era_dates(text: str) -> str:
    """Rewrite every B.E. year in ``text`` to 'CE (B.E. NNNN)', preserving the
    original so the citation stays faithful. 'Act B.E. 2562' -> 'Act 2019 (B.E.
    2562)'. No-op when there is no B.E. token."""

    def _sub(m: re.Match[str]) -> str:
        be = int(m.group(1))
        return f"{be_year_to_ce(be)} (B.E. {be})"

    return _BE_RE.sub(_sub, text or "")
