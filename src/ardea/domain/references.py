"""Legal cross-reference extraction — the engine behind reference-chasing.

Statutes constantly point at *other* instruments: amending Acts, subsidiary
regulations, orders made under a section. Following those references is how ARDEA
surfaces NEW evidence beyond the sample kit, so we detect them from the document
text here (pure / no I/O) and let the discovery agent resolve them to URLs.

Two forms are recognised:
  * named instruments  — "Personal Data Protection (Transfer) Regulations 2021"
  * act numbers        — "Act 26 of 2012", "Act 709"

This module also refines a citation to PARAGRAPH precision (`cite_ref`), which the
submission template requires: "Include article number AND paragraph ... Never
write just 'Art. 26'". The chunker labels a chunk by its section boundary alone
("Section 26"), so the paragraph is recovered deterministically from the quoted
clause itself — no LLM, no guessing.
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


# A leading paragraph marker on a quoted clause. Real drafting puts it right at
# the start of the operative text, in one of three shapes:
#   "—(1) An organisation shall not transfer ..."   (SG/MY SSO style)
#   "82.—(1) Every person carrying on a business"   (section number repeated)
#   "(3) Subsection (1) shall not apply where ..."  (bare)
# An optional sub-paragraph is captured too ("(1)(a)"). Anchored at the start, so
# a "(1)" occurring mid-sentence as a cross-reference is never mistaken for the
# clause's own number.
_PARA_RE = re.compile(
    r"^\s{0,8}(?:(\d{1,3}[A-Z]?)\s{0,4})?[.—–-]{0,3}\s{0,4}"
    r"(\(\s{0,2}\d{1,3}[A-Za-z]?\s{0,2}\)(?:\s{0,2}\(\s{0,2}[a-z]{1,3}\s{0,2}\))?)"
)
# The section number inside a chunk label ("Section 26" -> "26", "Section 6A" -> "6A").
_REF_NUM_RE = re.compile(r"(\d{1,3}[A-Z]?)")


def paragraph_marker(excerpt: str) -> str:
    """Leading paragraph marker of a quoted clause ('(1)', '(2A)', '(1)(a)'); '' if none."""
    return _lead_and_marker(excerpt)[1]


def _lead_and_marker(excerpt: str) -> tuple[str, str]:
    """Split a clause's opening into (its own section number, paragraph marker).

    "26.—(1) An organisation ..." -> ("26", "(1)");  "—(3) Subsection ..." -> ("", "(3)").
    The leading number is DISCONFIRMING EVIDENCE, not noise: if the clause states a
    section number, it must agree with the chunk's label or the label is wrong.
    """
    m = _PARA_RE.match(excerpt or "")
    if not m:
        return "", ""
    return (m.group(1) or "").strip(), re.sub(r"\s+", "", m.group(2))


def cite_ref(article_ref: str, excerpt: str) -> str:
    """Refine a section-level ref to paragraph precision using the quoted clause.

    "Section 26" + "—(1) An organisation shall not transfer ..." -> "Section 26(1)".
    Returns `article_ref` unchanged when the clause carries no paragraph marker, or
    when the ref already specifies one — this only ever ADDS precision that is
    verifiably present in the source text.
    """
    if not article_ref or "(" in article_ref:
        return article_ref
    lead, marker = _lead_and_marker(excerpt)
    if not marker:
        return article_ref
    # The clause names its own section: it MUST agree with the chunk's label.
    # A mismatch means the chunk boundary is wrong (a re-typeset or OCR'd header
    # the chunker missed), so the section-level ref is already suspect — refining
    # it would turn a vague citation into a confidently WRONG one. Refuse.
    if lead:
        ref_num = _REF_NUM_RE.search(article_ref)
        if not ref_num or ref_num.group(1) != lead:
            return article_ref
    return f"{article_ref}{marker}"
