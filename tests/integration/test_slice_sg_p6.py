"""End-to-end vertical slice: Singapore × Pillar 6, fully offline.

Exercises every port (search -> authority -> crawl -> extract -> chunk -> embed
-> map -> verify -> export) and asserts the anti-hallucination invariant: every
exported snippet is verbatim-verifiable against the source document.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import OFFICIAL_COLUMNS, Pillar, ReviewStatus
from ardea.pipeline import run_pipeline, write_outputs


@pytest.mark.integration
def test_sg_pillar6_end_to_end(tmp_path: Path) -> None:
    container = build_container(get_settings())
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)

    assert result.country == "SG"
    assert result.taxonomy_profile == "guide"
    assert result.rows, "expected at least one mapped provision"

    # Discovery gated the seeds (sso binding, pdpc/csa guidance) as authoritative.
    assert any(s.domain == "sso.agc.gov.sg" for s in result.sources)

    # PDPA Section 26 (cross-border transfer) maps to a Pillar 6 indicator.
    s26 = [r for r in result.rows if "26" in r.article_section and r.indicator_id.startswith("P6-")]
    assert s26, "expected Section 26 -> P6 mapping"
    assert "transfer" in s26[0].verbatim_snippet.lower()
    assert s26[0].source_url.startswith("https://sso.agc.gov.sg")

    # Anti-hallucination invariant: nothing exported unless verbatim-verified.
    for vm in result.verified:
        if vm.status is not ReviewStatus.REJECTED:
            assert vm.verbatim_ok

    # Export writes the official CSV schema exactly + the JSON/cost artifacts.
    paths = write_outputs(result, tmp_path)
    # utf-8-sig: the writer emits an Excel BOM (so non-Latin snippets don't mojibake).
    with paths["csv"].open(encoding="utf-8-sig") as fh:
        header = next(csv.reader(fh))
    assert tuple(header) == OFFICIAL_COLUMNS
    assert paths["json"].exists()
    assert paths["cost_estimate"].exists()
    assert paths["discovery_log"].exists()


@pytest.mark.integration
def test_flag_for_review_is_selective_not_universal() -> None:
    """#70: `Flag for Review` is a SUBSTANTIVE / legal-ambiguity signal, not a
    restatement of 'below auto-accept confidence'. In the clean offline SG P6 run
    the regulatory provisions are verbatim-verified, in-scope and non-conflicting —
    so none should be flagged, even though most sit below auto-accept and therefore
    carry the separate `needs_verification` routing signal instead."""
    container = build_container(get_settings())
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)
    reg = [r for r in result.rows if r.indicator_id != "P6-I5"]  # exclude TAPED commitment
    assert reg, "expected regulatory rows"

    # The optics bug this fixes: previously EVERY regulatory row was flagged.
    assert not all(r.flag_for_review for r in reg), "flags must not be universal (#70)"
    # A conservatively-scored (below-auto-accept) but otherwise clean row is NOT
    # flagged, yet still surfaces its conservatism via needs_verification.
    below = [r for r in reg if (r.confidence or 0.0) < 0.75 and not r.flag_for_review]
    assert below, "expected clean below-auto-accept rows that are unflagged"
    assert all(r.needs_verification for r in below)
    # The two signals are distinct: flag ⊆ needs_verification (a flag is always a
    # reason to verify, but not every verify-needed row is a legal-ambiguity flag).
    assert all(r.needs_verification for r in reg if r.flag_for_review)


@pytest.mark.integration
def test_no_evidence_indicator_ships_a_cited_absence_row() -> None:
    """#49: an indicator with no accepted evidence appears as a cited score-0 row
    naming the general framework law — not a silently omitted row. Offline, SG P6
    yields nothing for at least one regulatory indicator, so an absence row citing
    the PDPA must be present, honest (no fabricated snippet, KNOWN, verify-me),
    and score-stamped by the Zone-3 pass."""
    result = run_pipeline(build_container(get_settings()), "SG", Pillar.CROSS_BORDER)
    absent = [r for r in result.rows if r.notes.startswith("absence_row:")]
    assert absent, "expected at least one absence row on the offline SG P6 run"
    for row in absent:
        assert row.law_name == "Personal Data Protection Act 2012"
        assert row.source_url == "https://sso.agc.gov.sg/Act/PDPA2012"
        assert row.verbatim_snippet == ""  # never fabricated
        assert row.discovery_tag.value == "KNOWN"  # no NEW inflation
        assert row.needs_verification  # a crawl miss can masquerade as absence
        assert row.rdtii_score is not None  # stamped by the pillar scorer
        assert 0 < len(row.mapping_rationale) <= 300
    # An absence row exists ONLY for indicators with no mapped evidence.
    evidenced = {r.indicator_id for r in result.rows if not r.notes.startswith("absence_row:")}
    assert not any(r.indicator_id in evidenced for r in absent)


@pytest.mark.integration
def test_reference_chasing_surfaces_subsidiary_regs() -> None:
    """The agent navigates sso portal -> PDPA -> Transfer Regulations (NEW evidence)."""
    container = build_container(get_settings())
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)

    assert any(
        s.discovered_via == "reference_chase" for s in result.sources
    ), "expected the reference-chaser to follow a cross-reference"
    assert any(
        "Transfer-Regs" in r.source_url for r in result.rows
    ), "expected a provision mapped from the reference-chased subsidiary regulations"


@pytest.mark.integration
def test_cli_runs_offline(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from ardea.cli import app

    result = CliRunner().invoke(
        app, ["--country", "Singapore", "--pillar", "6", "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "SG_P6" / "SG_P6.csv").exists()


@pytest.mark.integration
def test_scanned_source_skipped_when_ocr_unavailable() -> None:
    """A scanned PDF in the corpus must never crash a machine without an OCR
    backend: discovery skips the unprocessable document and the run proceeds.

    Simulates the offline CI profile (no ocr/extract extras) by making the OCR
    engine raise the way a missing dependency would.
    """
    container = build_container(get_settings())

    class _NoOcr:
        def ocr(self, data: bytes) -> tuple[str, float]:
            raise ImportError("No module named 'pytesseract'")

    container.extractor._ocr = _NoOcr()
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)

    assert result.rows, "the HTML provisions should still map"
    assert not any(r.source_url.endswith(".pdf") for r in result.rows)
    assert any((s.quarantine_reason or "").startswith("extract_failed") for s in result.sources)


@pytest.mark.integration
def test_html_rows_carry_anchored_location_reference() -> None:
    """Issue #18: HTML provisions deep-link to the cited clause (path#anchor)."""
    container = build_container(get_settings())
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)

    html_rows = [r for r in result.rows if not r.source_url.endswith(".pdf")]
    assert html_rows, "expected HTML-sourced provisions"
    s26 = next(r for r in html_rows if r.article_section == "Section 26")
    assert s26.location_reference == "/Act/PDPA2012#pr26"
