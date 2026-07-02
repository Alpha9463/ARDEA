"""Consolidating duplicate provisions must not drop a review signal OR its reason.

`_merge_sources` folds a duplicate instrument (same provision, different law/URL)
into the kept row. A human-review signal — the legal-ambiguity `flag_for_review`
OR the below-auto-accept `needs_verification` (#70) — must survive the merge, and
so must the note explaining it, so a reviewer never sees a signal without its cause.
"""

from __future__ import annotations

from ardea.domain.models import DiscoveryTag, OutputRow
from ardea.pipeline.runner import _merge_sources


def _row(**overrides: object) -> OutputRow:
    base: dict[str, object] = {
        "economy": "SG",
        "law_name": "Personal Data Protection Act 2012",
        "indicator_id": "P6-I4",
        "article_section": "Section 26",
        "discovery_tag": DiscoveryTag.KNOWN,
        "verbatim_snippet": "transfer of personal data outside Singapore",
        "source_url": "https://sso.agc.gov.sg/Act/PDPA2012",
    }
    base.update(overrides)
    return OutputRow(**base)  # type: ignore[arg-type]


def test_needs_verification_signal_and_note_both_propagate() -> None:
    # A clean, auto-accepted kept row absorbs a below-auto-accept twin.
    into = _row(needs_verification=False, flag_for_review=False, notes="")
    other = _row(
        source_url="https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs",
        needs_verification=True,
        flag_for_review=False,
        notes="below_auto_accept_confidence",
    )
    _merge_sources(into, other)
    assert into.needs_verification is True  # signal survives
    assert "below_auto_accept_confidence" in into.notes  # ...with its reason (the #70 P3 fix)
    assert into.flag_for_review is False  # a below-conf twin is not a legal-ambiguity flag


def test_flag_signal_and_note_propagate() -> None:
    into = _row(flag_for_review=False, needs_verification=False, notes="")
    other = _row(
        source_url="https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs",
        flag_for_review=True,
        needs_verification=True,
        notes="out_of_scope:government_data",
    )
    _merge_sources(into, other)
    assert into.flag_for_review is True
    assert into.needs_verification is True
    assert "out_of_scope:government_data" in into.notes
    # URL de-duplication still holds.
    assert into.source_urls.count("https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs") == 1


def test_clean_twin_leaves_signals_untouched() -> None:
    into = _row(flag_for_review=False, needs_verification=False, notes="")
    other = _row(needs_verification=False, flag_for_review=False, notes="")
    _merge_sources(into, other)
    assert into.flag_for_review is False
    assert into.needs_verification is False
    assert into.notes == ""
