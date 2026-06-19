"""Verifier adapter selection + CONFLICT routing.

These stay offline: ``DebertaVerifier``'s constructor is lazy (the transformers
pipeline is only built on first ``agrees`` call), so we can assert the container
*selects* it from config without downloading a model. The routing truth table
exercises the verifier's actual job — a disagreeing second opinion must force the
mapping into the CONFLICT queue regardless of LLM confidence.
"""

from __future__ import annotations

import pytest

from ardea.adapters.verify import DebertaVerifier, NoopVerifier
from ardea.config.settings import Settings
from ardea.container import _build_verifier
from ardea.domain.models import ReviewStatus
from ardea.pipeline.nodes import AUTO_ACCEPT_CONFIDENCE, _route


def test_noop_verifier_abstains() -> None:
    assert NoopVerifier().agrees("any text", "P6-I1", "some definition") is None


def test_build_verifier_is_config_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # Swapping the second opinion is one env var — no code change (modularity).
    monkeypatch.setenv("ARDEA_VERIFIER", "deberta")
    assert isinstance(_build_verifier(Settings()), DebertaVerifier)
    monkeypatch.setenv("ARDEA_VERIFIER", "noop")
    assert isinstance(_build_verifier(Settings()), NoopVerifier)


def test_deberta_construction_does_not_load_model() -> None:
    # Constructor must be cheap; the model loads lazily on first use.
    assert DebertaVerifier()._pipe is None


def test_disagreeing_verifier_forces_conflict() -> None:
    # Even a confident LLM mapping is routed to CONFLICT when the verifier dissents.
    assert _route(confidence=0.99, conflict=False, classifier=False) is ReviewStatus.CONFLICT


def test_abstaining_verifier_does_not_block_auto_accept() -> None:
    # None (abstain) leaves routing to confidence alone — high confidence accepts.
    assert (
        _route(AUTO_ACCEPT_CONFIDENCE, conflict=False, classifier=None) is ReviewStatus.AUTO_ACCEPT
    )


def test_agreeing_verifier_preserves_confidence_routing() -> None:
    assert _route(0.99, conflict=False, classifier=True) is ReviewStatus.AUTO_ACCEPT
    assert _route(0.10, conflict=False, classifier=True) is ReviewStatus.REVIEW


def test_explicit_conflict_flag_overrides_everything() -> None:
    assert _route(0.99, conflict=True, classifier=True) is ReviewStatus.CONFLICT
