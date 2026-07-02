"""Output rows must serialise in the exact official template column order."""

from __future__ import annotations

from ardea.domain.models import OUTPUT_COLUMNS, Coverage, DiscoveryTag, OutputRow


def _col(name: str) -> int:
    return OUTPUT_COLUMNS.index(name)


def test_column_count_and_order() -> None:
    row = OutputRow(
        economy="Singapore",
        law_name="Personal Data Protection Act 2012",
        law_number="Act 26 of 2012",
        last_amended="2025",
        pillar=6,
        indicator_id="P6-I1",
        coverage=Coverage.HORIZONTAL,
        article_section="Section 26",
        discovery_tag=DiscoveryTag.NEW,
        location_reference="page 14",
        verbatim_snippet="An organisation shall not transfer any personal data...",
        mapping_rationale="S.26 prohibits cross-border transfer as the default.",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        confidence=0.93,
        relevance=0.88,
        rdtii_score=1.0,
        flag_for_review=True,
        needs_verification=True,
        notes="",
    )
    ordered = row.as_ordered()
    assert len(ordered) == len(OUTPUT_COLUMNS) == 20
    assert ordered[_col("Pillar")] == "6"
    assert ordered[_col("Indicator ID")] == "P6-I1"
    assert ordered[_col("Coverage")] == "horizontal"
    assert ordered[_col("Discovery Tag")] == "NEW"
    assert ordered[_col("Confidence")] == "0.93"
    assert ordered[_col("Relevance")] == "0.88"
    assert ordered[_col("RDTII Score")] == "1.00"
    assert ordered[_col("Flag for Review")] == "Yes"
    assert ordered[_col("Needs Verification")] == "Yes"


def test_blank_confidence_and_flag_default() -> None:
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
    ordered = row.as_ordered()
    assert ordered[_col("Confidence")] == ""
    assert ordered[_col("Relevance")] == ""
    assert ordered[_col("RDTII Score")] == ""
    assert ordered[_col("Flag for Review")] == "No"
    assert ordered[_col("Needs Verification")] == "No"


def test_multi_law_and_url_render_joined() -> None:
    row = OutputRow(
        economy="SG",
        law_name="PDPA 2012",
        indicator_id="P6-I4",
        article_section="Section 26",
        discovery_tag=DiscoveryTag.KNOWN,
        verbatim_snippet="transfer of personal data outside Singapore",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        source_urls=[
            "https://sso.agc.gov.sg/Act/PDPA2012",
            "https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs",
        ],
        law_names=["PDPA 2012", "Transfer Regulations 2021"],
    )
    ordered = row.as_ordered()
    assert "\n".join(row.source_urls) == ordered[_col("Source URL")]
    assert "Transfer Regulations 2021" in ordered[_col("Law Name")]
