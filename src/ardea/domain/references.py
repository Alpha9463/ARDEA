"""Legal cross-reference extraction — the engine behind reference-chasing.

Statutes constantly point at *other* instruments: amending Acts, subsidiary
regulations, orders made under a section. Following those references is how ARDEA
surfaces NEW evidence beyond the sample kit, so we detect them from the document
text here (pure / no I/O) and let the discovery agent resolve them to URLs.

Two forms are recognised:
  * named instruments  — "Personal Data Protection (Transfer) Regulations 2021"
  * act numbers        — "Act 26 of 2012", "Act 709"
"""

from __future__ import annotations

import re

# A title-case word or a parenthetical. No "." so a name cannot swallow a
# sentence boundary ("...Chambers. Personal Data Protection Act").
_WORD = r"(?:[A-Z][A-Za-z&'-]*|\([A-Za-z0-9 ,'&/-]+\))"
_CONNECT = r"(?:of|and|for|the|on|to|in)"
_TYPE = r"(?:Acts?|Regulations?|Order|Rules|Notification|Decree|By-laws|Code|Ordinance)"

# A named instrument: a Title-Case name (1-8 tokens) ending in a legal type word,
# optionally followed by a 4-digit year. Separators are HORIZONTAL whitespace
# only, so a reference never spans across lines / list items.
_NAME = rf"{_WORD}(?:[ \t]+(?:{_WORD}|{_CONNECT})){{0,8}}"
_NAMED_RE = re.compile(rf"\b({_NAME}[ \t]+{_TYPE}(?:[ \t]+\d{{4}})?)")

# "Act 26 of 2012" / "Act 709" — but NOT "Act 2012" (a bare year, not a number).
_ACTNO_RE = re.compile(r"\bAct\s+(?:No\.?\s*)?(\d{1,4})(\s+of\s+\d{4})?\b")


def _is_bare_year(match: re.Match[str]) -> bool:
    number, of_year = match.group(1), match.group(2)
    return of_year is None and len(number) == 4 and 1900 <= int(number) <= 2099


# Connector/type words that must never stand alone as a "reference".
_TOO_GENERIC = {"this act", "the act", "an act", "the regulations", "this code"}


def normalize_reference(ref: str) -> str:
    """Lower-case, collapse whitespace — for matching titles to link anchors."""
    return re.sub(r"\s+", " ", ref.strip().lower())


def extract_references(text: str) -> list[str]:
    """Return distinct legal-instrument references found in ``text``.

    Order-preserving and de-duplicated (case-insensitively). Filters out vacuous
    self-references like "this Act".
    """
    seen: set[str] = set()
    out: list[str] = []
    for match in _NAMED_RE.finditer(text):
        ref = re.sub(r"\s+", " ", match.group(1).strip())
        key = ref.lower()
        if key in _TOO_GENERIC or key in seen:
            continue
        # Require at least two words so a bare "Act"/"Regulations" is rejected.
        if len(ref.split()) < 2:
            continue
        seen.add(key)
        out.append(ref)
    for match in _ACTNO_RE.finditer(text):
        if _is_bare_year(match):
            continue
        ref = re.sub(r"\s+", " ", match.group(0).strip())
        key = ref.lower()
        if key not in seen:
            seen.add(key)
            out.append(ref)
    return out
