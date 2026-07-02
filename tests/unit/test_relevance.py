"""Relevance gate: in-scope vs out-of-scope, and the 0.0-boundary (regression).

An explicit relevance of 0.0 from the model means "out of scope" and must NOT be
rebound to the in-scope default — only a *silent* (None) relevance defaults."""

from __future__ import annotations

import pytest

from ardea.config import load_indicator_registry
from ardea.domain.relevance import DEFAULT_RELEVANCE, assess_relevance


def _spec(code: str = "P6-I4"):
    spec = load_indicator_registry("guide").get(code)
    assert spec is not None
    return spec


def test_silent_relevance_defaults_to_in_scope() -> None:
    v = assess_relevance(_spec(), "a cross-border transfer clause", model_relevance=None)
    assert v.relevance == DEFAULT_RELEVANCE and v.in_scope


def test_explicit_zero_is_out_of_scope_not_defaulted() -> None:
    v = assess_relevance(_spec(), "an unrelated clause", model_relevance=0.0)
    assert v.relevance == 0.0
    assert v.in_scope is False
    assert v.reason == "out_of_scope:low_relevance"


def test_explicit_high_relevance_in_scope() -> None:
    v = assess_relevance(_spec(), "transfer of personal data", model_relevance=0.9)
    assert v.in_scope and v.relevance == 0.9


def test_government_data_carveout_forces_out_of_scope() -> None:
    # P6-I1's scope_notes exclude government data from scoring.
    v = assess_relevance(_spec("P6-I1"), "applies to government data held by a public agency", 0.95)
    assert v.in_scope is False
    assert v.reason == "out_of_scope:government_data"


# --- #49: enabling power != measure ---


def test_bare_enabling_power_is_out_of_scope() -> None:
    v = assess_relevance(
        _spec(),
        "The Minister may make regulations providing for the transfer of personal data.",
        model_relevance=0.9,
    )
    assert v.in_scope is False
    assert v.reason == "out_of_scope:enabling_power"
    assert v.relevance <= 0.2  # excluded from scoring like the gov-data carve-out


def test_power_plus_obligation_is_substantive_and_scores() -> None:
    # A clause that empowers AND imposes duties is a measure, not a bare power.
    v = assess_relevance(
        _spec(),
        "The Authority may issue codes of practice, and an organisation shall not "
        "transfer personal data outside Singapore except in accordance with them.",
        model_relevance=0.9,
    )
    assert v.in_scope is True
    assert v.reason == "in_scope"


def test_obligation_without_power_language_unaffected() -> None:
    v = assess_relevance(
        _spec(),
        "An organisation shall not transfer any personal data to a country outside "
        "Singapore except in accordance with prescribed requirements.",
        model_relevance=0.9,
    )
    assert v.in_scope is True


@pytest.mark.parametrize(
    "excerpt",
    [
        "The Minister may make regulations. No person may transfer personal data overseas.",
        "The Authority may prescribe rules; a data user may not transfer data outside Malaysia.",
        "The Commissioner may issue codes. Transfer is permitted only if consent is obtained.",
        "The Minister may make regulations. It is unlawful to transfer personal data abroad.",
    ],
)
def test_restriction_without_shall_defeats_enabling_carveout(excerpt: str) -> None:
    # Genuine restrictions phrased without "shall/must" (may not / no person may /
    # permitted only / unlawful) must NOT be mistaken for a bare enabling power.
    from ardea.domain.relevance import is_bare_enabling_power

    assert is_bare_enabling_power(excerpt) is False
    v = assess_relevance(_spec(), excerpt, model_relevance=0.9)
    assert v.in_scope is True and v.reason == "in_scope"


def test_enabling_power_detector_is_sentence_bounded() -> None:
    # The power phrase and the instrument type in DIFFERENT sentences must not
    # combine into a false positive across the '.' boundary.
    from ardea.domain.relevance import is_bare_enabling_power

    assert is_bare_enabling_power("The Minister may make regulations for this Part.") is True
    assert (
        is_bare_enabling_power(
            "The Minister may decide. Data controllers keep records under the regulations."
        )
        is False
    )
