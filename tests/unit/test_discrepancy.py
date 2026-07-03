"""Baseline error-checking flags non-government citations without false-flagging
legitimate government sub-agencies (reuses the same authority gate as the crawler).
"""

from __future__ import annotations

from ardea.adapters.authority import AuthorityGate
from ardea.config import load_authorities
from ardea.domain.discrepancy import check_baseline_sources


def _gate() -> AuthorityGate:
    return AuthorityGate(load_authorities())


def test_non_government_mirror_is_flagged() -> None:
    inv = [
        {
            "law": "Personal Data Protection Act (Act 709) 2010",
            "url": "https://mohre.um.edu.my/x.pdf",
        },
    ]
    out = check_baseline_sources(
        "MY", inv, _gate().judge, suggested_official_source="https://lom.agc.gov.my/"
    )
    assert len(out) == 1
    assert out[0].issue == "non_official_source"
    assert out[0].baseline_host == "mohre.um.edu.my"
    assert out[0].suggested_official_source == "https://lom.agc.gov.my/"


def test_government_subagency_is_not_flagged() -> None:
    # hasil.gov.my (Inland Revenue) and bnm.gov.my (central bank) are legitimate
    # government domains even though they aren't the AGC legislation portal.
    inv = [
        {"law": "Income Tax Act (Act 53) 1967", "url": "https://www.hasil.gov.my/act53.pdf"},
        {"law": "Financial Services Act (Act 758) 2013", "url": "https://www.bnm.gov.my/fsa.pdf"},
    ]
    assert check_baseline_sources("MY", inv, _gate().judge) == []


def test_missing_url_is_flagged() -> None:
    out = check_baseline_sources("MY", [{"law": "Some Act 2020", "url": ""}], _gate().judge)
    assert len(out) == 1
    assert out[0].issue == "missing_source_url"


def test_dedup_by_law_and_host() -> None:
    inv = [
        {"law": "Act X", "url": "https://cyrilla.org/a"},
        {"law": "Act X", "url": "https://cyrilla.org/b"},  # same law+host -> one finding
    ]
    assert len(check_baseline_sources("MY", inv, _gate().judge)) == 1


def test_empty_inventory_is_empty() -> None:
    assert check_baseline_sources("MY", [], _gate().judge) == []
