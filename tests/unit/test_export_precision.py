"""Export precision — the over-mapping / absence-inflation defect.

An absence indicator ("Lack of a comprehensive framework") otherwise attracts the
WHOLE Act: the model cites the short title, Part/Schedule headings and bare running
headers, and cites the same provision several times. ``_select_export_rows`` trims
that to the strongest DISTINCT evidence — WITHOUT ever dropping a distinct
substantive provision, and logging every drop.
"""

from __future__ import annotations

from ardea.domain.models import DiscoveryTag, OutputRow
from ardea.pipeline.runner import _select_export_rows


class _RecordingTrace:
    """A trace sink that records events, so a test can assert drops are logged."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def event(self, name: str, **fields: object) -> None:
        self.events.append((name, fields))


def _row(
    indicator: str,
    article: str,
    excerpt: str,
    *,
    confidence: float = 0.88,
    relevance: float = 1.0,
    url: str = "https://sso.agc.gov.sg/Act/PDPA2012",
    law: str = "Personal Data Protection Act 2012",
) -> OutputRow:
    return OutputRow(
        economy="Singapore",
        law_name=law,
        indicator_id=indicator,
        article_section=article,
        discovery_tag=DiscoveryTag.KNOWN,
        verbatim_snippet=excerpt,
        source_url=url,
        source_urls=[url],
        confidence=confidence,
        relevance=relevance,
    )


def test_absence_inflated_set_collapses_to_strongest_distinct_evidence() -> None:
    """Boilerplate + out-of-scope + a duplicate all fall away; distinct law survives.

    The pre-fix assembly de-duplicated only on an EXACT (indicator, section, snippet)
    key, so it kept the short title, the Part heading, the all-caps header, the
    out-of-scope row, AND both copies of Section 13 — six rows. Precision export keeps
    the two DISTINCT substantive provisions (Section 13, Section 14(1)).
    """
    trace = _RecordingTrace()
    candidates = [
        _row("P7-I1", "Section 1", "This Act is the Personal Data Protection Act 2012."),
        _row(
            "P7-I1",
            "Section 12",
            "PART 4 COLLECTION, USE AND DISCLOSURE OF PERSONAL DATA Division 1 — Consent",
        ),
        _row("P7-I1", "Section 13", "13. An organisation must not collect personal data"),
        # A near-duplicate of the Section 13 row (a more complete quote of the same
        # clause) — must collapse, not survive as a second row.
        _row(
            "P7-I1",
            "Section 13",
            "13. An organisation must not collect personal data without consent",
        ),
        _row("P7-I1", "Section 14(1)", "14.—(1) An individual has not given consent"),
        _row("P7-I1", "Section 68", "PERSONAL DATA PROTECTION", confidence=0.5),
        # Out-of-scope: below the scorer's in-scope threshold -> excluded from score,
        # and must not leak into the export either.
        _row(
            "P7-I1",
            "Section 27",
            "Where an organisation transfers data overseas",
            confidence=0.35,
            relevance=0.2,
        ),
    ]

    kept = _select_export_rows(candidates, trace)

    articles = sorted(r.article_section for r in kept)
    assert articles == ["Section 13", "Section 14(1)"], articles
    # The surviving Section 13 row is the STRONGER (more complete) quote.
    s13 = next(r for r in kept if r.article_section == "Section 13")
    assert s13.verbatim_snippet.endswith("without consent")

    # Every drop is recorded (never a silent truncation), with its reason.
    reasons = sorted(f["reason"] for _, f in trace.events)
    assert reasons == [
        "near_duplicate_provision",
        "out_of_scope_relevance",
        "short_title",
        "structural_heading",
        "structural_heading",
    ]


def test_distinct_provisions_are_kept_whole() -> None:
    """A set of genuinely distinct provisions is never thinned — including two
    different sub-provisions that share a section/paragraph label but quote
    different operative text (the real MY 'Section 6(1)' twin)."""
    trace = _RecordingTrace()
    candidates = [
        _row("P7-I1", "Section 13", "13. An organisation must not collect personal data"),
        _row("P7-I1", "Section 14(1)", "14.—(1) An individual has not given consent"),
        _row("P7-I1", "Section 16(1)", "16.—(1) On giving reasonable notice, an individual may"),
        _row("P7-I1", "Section 21(1)", "21.—(1) On request of an individual, an organisation must"),
        # Same (indicator, article) label, DIFFERENT operative text — distinct evidence.
        _row("P7-I1", "Section 6(1)", "6.—(1) A data user shall not process personal data"),
        _row("P7-I1", "Section 6(1)", "6.—(1) A data user shall take practical steps to protect"),
    ]

    kept = _select_export_rows(candidates, trace)

    assert len(kept) == 6
    assert not trace.events  # nothing dropped
    # Both distinct Section 6(1) sub-provisions survive.
    s6 = [r for r in kept if r.article_section == "Section 6(1)"]
    assert len(s6) == 2


def test_cross_law_containment_stays_distinct_never_misattributes() -> None:
    """Two provisions from DIFFERENT laws sharing an indicator+section label, whose
    quotes NEST (one a strict substring of the other) but DIFFER, must stay two
    DISTINCT rows — never collapse.

    Pre-fix the bucket key was (indicator, article_section) with NO law identity and
    the merge test was containment, so these collapsed to ONE row whose Law cell
    listed BOTH laws paired with the longer PDPA quote — a quote the Public Sector
    (Governance) Act does NOT contain — and the shorter distinct quote was DROPPED.
    """
    trace = _RecordingTrace()
    a = _row(
        "P7-I1",
        "Section 3",
        "A public authority must protect personal data",
        confidence=0.80,
        law="Public Sector (Governance) Act",
        url="https://sso.agc.gov.sg/Act/PSGA2018",
    )
    b = _row(
        "P7-I1",
        "Section 3",
        "A public authority must protect personal data in its possession by reasonable security arrangements",
        confidence=0.90,
        law="Personal Data Protection Act 2012",
        url="https://sso.agc.gov.sg/Act/PDPA2012",
    )

    kept = _select_export_rows([a, b], trace)

    assert len(kept) == 2
    assert {r.law_name for r in kept} == {
        "Public Sector (Governance) Act",
        "Personal Data Protection Act 2012",
    }
    # No cross-law contamination: each surviving row lists ONLY its own law, paired
    # with a quote that law genuinely contains.
    for r in kept:
        assert r.all_laws() == [r.law_name]
    assert not trace.events  # nothing dropped


def test_near_duplicate_across_instruments_merges_sources() -> None:
    """The same provision quoted from two instruments/URLs consolidates to one row
    that lists both URLs — the multi-law/multi-URL consolidation, preserved."""
    trace = _RecordingTrace()
    a = _row(
        "P7-I1",
        "Section 26(1)",
        "26.—(1) An organisation shall not transfer personal data",
        url="https://sso.agc.gov.sg/Act/PDPA2012",
    )
    b = _row(
        "P7-I1",
        "Section 26(1)",
        "26.—(1) An organisation shall not transfer personal data",
        url="https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs",
    )

    kept = _select_export_rows([a, b], trace)

    assert len(kept) == 1
    assert set(kept[0].source_urls) == {
        "https://sso.agc.gov.sg/Act/PDPA2012",
        "https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs",
    }
    assert trace.events[0][1]["reason"] == "near_duplicate_provision"
