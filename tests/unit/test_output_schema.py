"""Output rows must serialise in the exact official template column order."""

from __future__ import annotations

from ardea.domain.models import OUTPUT_COLUMNS, DiscoveryTag, OutputRow


def test_column_count_and_order() -> None:
    row = OutputRow(
        economy="Singapore",
        law_name="Personal Data Protection Act 2012",
        law_number="Act 26 of 2012",
        last_amended="2025",
        indicator_id="P6-I1",
        article_section="Section 26",
        discovery_tag=DiscoveryTag.NEW,
        location_reference="page 14",
        verbatim_snippet="An organisation shall not transfer any personal data...",
        mapping_rationale="S.26 prohibits cross-border transfer as the default.",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        confidence=0.93,
        notes="",
    )
    ordered = row.as_ordered()
    assert len(ordered) == len(OUTPUT_COLUMNS) == 13
    assert ordered[4] == "P6-I1"
    assert ordered[6] == "NEW"
    assert ordered[11] == "0.93"


def test_blank_confidence_renders_empty() -> None:
    row = OutputRow(
        economy="SG",
        law_name="X",
        indicator_id="P7-I1",
        article_section="S 1",
        discovery_tag=DiscoveryTag.KNOWN,
        verbatim_snippet="some verbatim text here",
        source_url="https://example.gov.sg",
        confidence=None,
    )
    assert row.as_ordered()[11] == ""
