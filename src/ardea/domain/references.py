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


# A subsection OPENER as it appears in the running source text — "(1)", "—(2)",
# "26.—(1)", "(1)(a)". Anchored to a line start (re.MULTILINE) so an inline
# cross-reference such as "under subsection (1)(b)" — which sits mid-line, after a
# word — is never mistaken for the clause's own opening. This is the SOURCE-CONTEXT
# analogue of `_PARA_RE` (which reads only an excerpt's leading chars).
_SUBSEC_OPENER_RE = re.compile(
    r"^[ \t]{0,8}(?:(\d{1,3}[A-Z]?)[ \t]{0,4})?[.—–-]{0,3}[ \t]{0,4}"
    r"(\(\s{0,2}\d{1,3}[A-Za-z]?\s{0,2}\)(?:\s{0,2}\(\s{0,2}[a-z]{1,3}\s{0,2}\))?)",
    re.MULTILINE,
)


def _section_number(article_ref: str) -> str:
    """'26' from 'Section 26', '15A' from 'Section 15A' — '' if none."""
    m = _REF_NUM_RE.search(article_ref or "")
    return m.group(1) if m else ""


def _governing_subsection(article_ref: str, source_text: str, offset: int) -> str:
    """Recover the subsection an excerpt sits in from its SOURCE CONTEXT.

    Live models frequently quote a clause MID-provision, so the excerpt carries no
    leading "(N)" marker (``_lead_and_marker`` yields nothing) and the citation
    would stay bare "Section 21". The governing subsection is the nearest
    line-anchored subsection opener ("(4)") at or before the excerpt's position
    ``offset`` WITHIN its own provision.

    Everything is read from ``source_text`` — never fabricated. The search is bounded
    to the provision ``article_ref`` names: we locate that section's own line-anchored
    header first, and only scan forward from there, so a prior section's subsection can
    never be attributed here. If the header cannot be located, or no opener precedes the
    excerpt, we return '' (the caller then keeps the honest bare section).
    """
    num = _section_number(article_ref)
    if not num or not source_text or offset is None or not (0 <= offset <= len(source_text)):
        return ""
    # Nearest line-anchored header for THIS section at or before the excerpt.
    header_re = re.compile(rf"^[ \t]{{0,4}}{re.escape(num)}[.—–-]", re.MULTILINE)
    sec_start: int | None = None
    for m in header_re.finditer(source_text, 0, offset + 1):
        sec_start = m.start()
    if sec_start is None:
        return ""
    end = min(len(source_text), offset + 16)
    marker = ""
    for m in _SUBSEC_OPENER_RE.finditer(source_text, sec_start, end):
        if m.start() > offset:
            break
        lead = (m.group(1) or "").strip()
        # An opener restating its own section number must AGREE with ours; a
        # mismatch means it belongs to a different provision — skip it (same
        # disconfirming discipline as the excerpt path).
        if lead and lead != num:
            continue
        marker = re.sub(r"\s+", "", m.group(2))
    return marker


def cite_ref(
    article_ref: str,
    excerpt: str,
    source_text: str | None = None,
    offset: int | None = None,
) -> str:
    """Refine a section-level ref to paragraph precision, verifiably from the source.

    "Section 26" + "—(1) An organisation shall not transfer ..." -> "Section 26(1)".

    Two verifiable sources of the paragraph, tried in order:
      1. the excerpt's own leading marker ("—(1) An organisation ...");
      2. when the excerpt starts MID-provision (no leading marker) and the caller
         supplies ``source_text`` + the excerpt's ``offset`` into it, the governing
         subsection recovered from the surrounding SOURCE CONTEXT.

    Returns `article_ref` unchanged when neither source yields a marker, or when the
    ref already specifies one — this only ever ADDS precision that is present in the
    source text, never a fabricated paragraph.
    """
    if not article_ref or "(" in article_ref:
        return article_ref
    lead, marker = _lead_and_marker(excerpt)
    if marker:
        # The clause names its own section: it MUST agree with the chunk's label.
        # A mismatch means the chunk boundary is wrong (a re-typeset or OCR'd header
        # the chunker missed), so the section-level ref is already suspect — refining
        # it would turn a vague citation into a confidently WRONG one. Refuse.
        if lead:
            ref_num = _REF_NUM_RE.search(article_ref)
            if not ref_num or ref_num.group(1) != lead:
                return article_ref
        return f"{article_ref}{marker}"
    # No leading marker on the excerpt: recover the governing subsection from context.
    context_marker = _governing_subsection(article_ref, source_text or "", offset)
    if context_marker:
        return f"{article_ref}{context_marker}"
    return article_ref


# ---------------------------------------------------------------------------
# Non-operative provision detection (export precision — over-mapping defect).
#
# Absence indicators ("Lack of a comprehensive framework") attract the WHOLE Act:
# the model cites the short title, the long title, Part/Schedule headings and bare
# running headers as "evidence". None of these create or withhold a right, so they
# are noise for a policy judge and bury the provisions that matter. We drop them
# from the EXPORT — but only on ROBUST, standard drafting formulae, never a guess:
# a bare-but-true citation always beats a wrongly-dropped substantive one.
# ---------------------------------------------------------------------------
# Strip a leading section marker ("1.", "68.", "15A.—") before matching a formula.
_LEADING_SECTION_MARKER_RE = re.compile(r"^\s*(?:\d{1,3}[A-Z]?[ \t]{0,4}[.—–-]{0,3}[ \t]{0,4})?")
# "is the" (a short title NAMES the Act: "This Act is the … Act 2012") or the
# "may be cited as" form — NOT a bare "is", which also opens real operative clauses
# ("This Act is subject to the Constitution", "This Act is binding on the Crown")
# that a human counts as framework evidence. Dropping those would delete real law.
_SHORT_TITLE_RE = re.compile(r"^This Act\s+(?:is\s+the\b|may be cited as\b)", re.I)
_LONG_TITLE_RE = re.compile(r"^An Act\s+(?:to|for)\b", re.I)
_CITATION_HEADER_RE = re.compile(r"^Act\s+\d+\s+of\s+\d{4}\b", re.I)
_STRUCT_HEADING_RE = re.compile(r"^(?:PART|DIVISION|SUBDIVISION|CHAPTER)\s+(?:[IVXLCDM]+|\d+)\b")
_SCHEDULE_HEADING_RE = re.compile(r"^(?:[A-Z]{2,}\s+)?SCHEDULE\b")


def non_operative_reason(excerpt: str) -> str:
    """Classify ``excerpt`` as non-operative drafting boilerplate, else ''.

    A positive is returned ONLY for high-precision, standard legislative forms that
    are never substantive evidence for or against any indicator:
      * ``short_title``        — "This Act is/ may be cited as the ... Act 20XX"
      * ``long_title``         — "An Act to/for ..."
      * ``citation_header``    — a reprint header "Act 26 of 2012 — ..."
      * ``structural_heading`` — a Part/Division/Chapter/Schedule heading, or a bare
                                 ALL-CAPS running header ("PERSONAL DATA PROTECTION").

    Anything with ordinary lowercase operative prose is treated as substantive and
    kept. The all-caps rule is safe because operative clauses are never all-caps.
    """
    text = (excerpt or "").strip()
    if not text:
        return ""
    core = _LEADING_SECTION_MARKER_RE.sub("", text, count=1).strip()
    if _SHORT_TITLE_RE.match(core):
        return "short_title"
    if _LONG_TITLE_RE.match(core):
        return "long_title"
    if _CITATION_HEADER_RE.match(core):
        return "citation_header"
    if _STRUCT_HEADING_RE.match(core) or _SCHEDULE_HEADING_RE.match(core):
        return "structural_heading"
    # A pure running header carries no lowercase letters at all.
    if any(c.isalpha() for c in text) and not any(c.islower() for c in text):
        return "structural_heading"
    return ""
