"""The deterministic verbatim verifier is ARDEA's anti-hallucination guarantee."""

from __future__ import annotations

from ardea.domain.verification import find_span, verify_excerpt

SOURCE = (
    "26.—(1) An organisation shall not transfer any personal data to a country "
    "or territory outside Singapore except in accordance with requirements "
    "prescribed under this Act."
)


def test_exact_match_returns_real_offsets() -> None:
    excerpt = "shall not transfer any personal data"
    span = find_span(excerpt, SOURCE)
    assert span is not None
    start, end = span
    assert SOURCE[start:end] == excerpt


def test_whitespace_tolerant_match() -> None:
    excerpt = "shall not   transfer\nany personal data"
    out = verify_excerpt(excerpt, SOURCE)
    assert out.ok
    assert out.canonical_excerpt == "shall not transfer any personal data"


def test_smart_quote_and_dash_tolerant() -> None:
    source = "The controller “shall not” transfer data—per se—abroad."
    out = verify_excerpt('"shall not" transfer data-per se-abroad', source)
    assert out.ok
    # Canonical excerpt is the SOURCE's own text, including its smart punctuation.
    assert out.canonical_excerpt is not None
    assert "“shall not”" in out.canonical_excerpt


def test_paraphrase_is_rejected() -> None:
    out = verify_excerpt("the law forbids sending personal data overseas", SOURCE)
    assert not out.ok
    assert out.reason == "excerpt_not_found_in_source"


def test_too_short_is_rejected() -> None:
    out = verify_excerpt("transfer", SOURCE)
    assert not out.ok
    assert out.reason == "excerpt_too_short"
