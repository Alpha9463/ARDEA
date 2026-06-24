"""Misinterpretation-trap + adjacent-indicator regression fixtures (issue #47).

The mapper must answer each indicator's CORE LEGAL QUESTION, not surface-match
vocabulary. The RDTII guide names traps that share keywords with the wrong
indicator:

* a bank-secrecy / customer-confidentiality duty is NOT a cross-border transfer
  ban (Banking-Act s.47 confidentiality -> not 6.1);
* a sectoral cyber-hygiene notice is NOT a horizontal cybersecurity framework
  (MAS Cyber Hygiene Notice -> 7.2 sectoral=0.5, never horizontal=0);

and the adjacent indicators are easy to conflate: ban / local-processing (6.1) vs
local-storage copy (6.2) vs local infrastructure (6.3) vs retention DURATION
(7.3); and an outright ban (6.1) vs a conditional-flow regime (6.4).

These fixtures pin the deterministic defences (the Pass-1 KEYWORD signal, the
sectoral coverage detector, and the Zone-3 scorer) so a future keyword/scope-note
edit cannot silently re-open a trap. The disambiguation assertions key on the
keyword signal — the embedding-independent layer a scope edit actually touches —
asking "did the WRONG indicator's vocabulary match this clause at all?". (Semantic
ranking / the floor gate are covered separately in ``test_candidate_ranking``;
they are not asserted here because the offline hash embedder's sub-threshold
cosines are deliberately noisy.)
"""

from __future__ import annotations

import functools

from ardea.adapters.llm import _classify_scope
from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import Coverage
from ardea.domain.scoring import Evidence, score_indicator


@functools.lru_cache(maxsize=1)
def _regulatory_specs() -> tuple[IndicatorSpec, ...]:
    registry = build_container(get_settings()).registry
    return tuple(s for s in registry.all() if s.is_regulatory)


def _keyword_hits(text: str) -> set[str]:
    """Indicator codes whose keywords lexically match ``text`` — the exact
    deterministic admission signal Pass-1 uses (``kw.lower() in text.lower()``)."""
    low = text.lower()
    return {
        s.code for s in _regulatory_specs() if any(kw.lower() in low for kw in (s.keywords or []))
    }


def _spec(code: str) -> IndicatorSpec:
    spec = next((s for s in _regulatory_specs() if s.code == code), None)
    assert spec is not None
    return spec


# --- Trap 1: confidentiality / bank secrecy is NOT a transfer ban (6.1) ------


def test_bank_confidentiality_duty_is_not_a_cross_border_ban() -> None:
    # Banking-Act s.47-style customer-secrecy duty: a non-disclosure obligation,
    # NOT a prohibition on moving data across the border.
    text = (
        "A bank in Singapore shall not, in any manner, disclose to any other person "
        "any information relating to the affairs or account of any of its customers."
    )
    hits = _keyword_hits(text)
    assert "P6-I1" not in hits  # confidentiality != cross-border transfer ban
    # It must not be miscast as any cross-border transfer mechanism either.
    assert "P6-I4" not in hits


# --- Trap 2: a sectoral cyber notice is NOT a horizontal cyber framework -----


def test_sectoral_cyber_notice_is_classified_sectoral_not_horizontal() -> None:
    # A MAS Cyber Hygiene-style notice binds a named sector (banks), so the
    # deterministic scope classifier must report it sectoral, never horizontal.
    text = (
        "Every bank in Singapore shall put in place a documented cyber security "
        "incident response plan for its critical information infrastructure."
    )
    coverage, _data_type, sector = _classify_scope(text)
    assert coverage == "sectoral"
    assert sector == "financial"


def test_sectoral_cyber_framework_scores_half_not_zero() -> None:
    # 7.2 is an absence indicator ('Lack of dedicated cybersecurity framework').
    # A sectoral framework is a PARTIAL framework -> 0.5; only a horizontal one
    # would (correctly) drive it to 0. The trap is scoring the sectoral MAS notice
    # as horizontal and thereby claiming a comprehensive framework exists.
    spec = _spec("P7-I2")
    sectoral = [
        Evidence(
            text="Every bank shall maintain a cyber security incident response plan.",
            coverage=Coverage.SECTORAL,
        )
    ]
    assert score_indicator(spec, sectoral).score == 0.5  # sector-specific, not comprehensive
    horizontal = [
        Evidence(
            text="Any organisation must comply with the national cybersecurity framework.",
            coverage=Coverage.HORIZONTAL,
        )
    ]
    assert score_indicator(spec, horizontal).score == 0.0  # comprehensive horizontal framework


def test_lexical_horizontal_phrase_cannot_override_a_sectoral_classification() -> None:
    # Even if a sectoral notice happens to contain a horizontal-sounding phrase
    # ("any person"), an explicit SECTORAL coverage signal must win, so the
    # absence indicator is not wrongly driven to 0 by an incidental phrase.
    spec = _spec("P7-I2")
    tricky = [
        Evidence(
            text="Any person operating a licensed bank shall report a cyber incident.",
            coverage=Coverage.SECTORAL,
        )
    ]
    assert score_indicator(spec, tricky).score == 0.5


# --- Adjacent-indicator disambiguation: 6.1 / 6.2 / 6.3 / 7.3 ----------------


def test_local_storage_copy_is_6_2_not_6_1_or_6_3() -> None:
    text = "A licensee shall store a copy of all subscriber records within Malaysia."
    hits = _keyword_hits(text)
    assert "P6-I2" in hits  # local STORAGE (a copy kept locally)
    assert "P6-I1" not in hits  # not a ban / local-processing requirement
    assert "P6-I3" not in hits  # not an infrastructure requirement


def test_local_infrastructure_is_6_3_not_6_2() -> None:
    text = (
        "An operator shall establish and maintain a data centre located within "
        "the country as a condition of providing the service."
    )
    hits = _keyword_hits(text)
    assert "P6-I3" in hits  # build/own local infrastructure
    assert "P6-I2" not in hits  # stronger than merely keeping a copy


def test_retention_duration_is_7_3_not_local_storage_6_2() -> None:
    # DURATION (how long), not LOCATION (where) -> retention 7.3, not storage 6.2.
    text = (
        "A telecommunications operator shall retain communications data for at least twelve months."
    )
    hits = _keyword_hits(text)
    assert "P7-I3" in hits
    assert "P6-I2" not in hits


# --- Adjacent-indicator disambiguation: 6.1 vs 6.4 ---------------------------


def test_outright_ban_is_6_1_not_conditional_flow_6_4() -> None:
    text = "An organisation shall not transfer any personal data to a country outside Singapore."
    hits = _keyword_hits(text)
    assert "P6-I1" in hits  # outright prohibition
    assert "P6-I4" not in hits  # no condition / mechanism named


def test_conditional_flow_regime_is_6_4_not_a_ban_6_1() -> None:
    text = (
        "An organisation may transfer personal data overseas only with the individual's "
        "consent to the transfer and where the recipient is bound by a comparable standard "
        "of protection."
    )
    hits = _keyword_hits(text)
    assert "P6-I4" in hits  # conditional cross-border flow (consent / adequacy)
    assert "P6-I1" not in hits  # it permits transfer subject to conditions, not a ban


def test_personal_data_type_detection() -> None:
    # Sanity: the deterministic data-type signal distinguishes personal data, which
    # is load-bearing for graded scoring (personal -> 1).
    _cov, dtype, _sector = _classify_scope(
        "An organisation must protect personal data of individuals."
    )
    assert dtype == "personal"
