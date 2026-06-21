"""Relevance gate: in-scope vs out-of-scope, and the 0.0-boundary (regression).

An explicit relevance of 0.0 from the model means "out of scope" and must NOT be
rebound to the in-scope default — only a *silent* (None) relevance defaults."""

from __future__ import annotations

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
