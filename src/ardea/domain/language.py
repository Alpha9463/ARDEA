"""Script/language heuristics for multilingual (final-round) mining.

The offline stub maps via English keywords, but the live Gemini mapper is fully
multilingual. The discovery + chunking heuristics, however, were English-only:
a Thai / Chinese / Russian gazette failed the section-boundary regex (so it was
never treated as a legal instrument) and the English-keyword relevance gate (so
it was filtered out) — meaning a foreign-language statute never reached the LLM
at all. These helpers let a foreign-language legal instrument through to the
mapper, which then quotes a verbatim excerpt *in the original language* (still a
real substring of the source, so the anti-hallucination gate is unaffected). Pure.
"""

from __future__ import annotations

# Anything at or above this code point is beyond Latin + IPA/diacritics, i.e. a
# non-Latin script (Cyrillic U+0400, Thai U+0E00, CJK U+4E00, Arabic U+0600, ...).
_LATIN_MAX = 0x2FF


def non_latin_ratio(text: str) -> float:
    """Fraction of the *alphabetic* characters that are non-Latin. 0.0 if none."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    non_latin = sum(1 for c in letters if ord(c) > _LATIN_MAX)
    return non_latin / len(letters)


def is_foreign_script(text: str, threshold: float = 0.2) -> bool:
    """True when the text is substantially non-Latin (Thai/Chinese/Russian/…).

    Used to (a) defer relevance to the LLM when English keywords cannot judge the
    text, and (b) chunk a statute the English section regex cannot segment."""
    return non_latin_ratio(text) >= threshold
