"""Third-party indicator 6.5 (P6-I5): binding cross-border data-flow commitments.

Covers the scoring polarity, the citation invariant (verbatim excerpt must be a
substring of its context), and that the curated SG/AU/MY records load and score 0
(all three are CPTPP parties with a binding Article 14.11 commitment).
"""

from __future__ import annotations

import pytest

from ardea.config import load_commitments, load_indicator_registry
from ardea.domain.absence import ABSENCE_SERVED_BY
from ardea.domain.commitments import (
    Commitment,
    CommitmentSet,
    commitment_rows,
    no_commitment_row,
    score_commitments,
)
from ardea.domain.models import DiscoveryTag


@pytest.fixture()
def p6i5():
    spec = load_indicator_registry().get("P6-I5")
    assert spec is not None, "P6-I5 must exist in the guide taxonomy"
    return spec


def _binding_set(country: str = "SG") -> CommitmentSet:
    return CommitmentSet(
        country=country,
        commitments=[
            Commitment(
                agreement="Comprehensive and Progressive Agreement for Trans-Pacific Partnership",
                short_name="CPTPP",
                provision_ref="Article 14.11",
                binding="binding",
                verbatim_excerpt="Each Party shall allow the cross-border transfer of information",
                context="2. Each Party shall allow the cross-border transfer of information by "
                "electronic means, including personal information.",
            )
        ],
        also_party_to=["RCEP"],
    )


def test_binding_agreement_scores_open(p6i5):
    """Party to >=1 binding agreement -> 6.5 scores 0 (open)."""
    score = score_commitments(p6i5, _binding_set())
    assert score.score == 0.0
    assert score.code == "P6-I5"
    assert "CPTPP" in score.rationale
    assert "RCEP" in score.rationale  # also_party_to surfaced in the rationale
    assert score.evidence_count == 1


def test_non_binding_only_scores_restrictive(p6i5):
    cset = CommitmentSet(
        country="XX",
        commitments=[
            Commitment(
                agreement="Some Framework",
                binding="non_binding",
                verbatim_excerpt="parties endeavour to permit data flows",
            )
        ],
    )
    assert score_commitments(p6i5, cset).score == 1.0


def test_no_record_scores_restrictive(p6i5):
    """No binding agreement on record -> the 'lack' is real -> score 1."""
    assert score_commitments(p6i5, None).score == 1.0


def test_commitment_row_is_cited_and_known(p6i5):
    rows = commitment_rows("SG", p6i5, _binding_set("SG"))
    assert len(rows) == 1
    row = rows[0]
    assert row.indicator_id == "P6-I5"
    assert row.economy == "SG"
    assert row.discovery_tag is DiscoveryTag.KNOWN  # TAPED reference, never over-claimed as NEW
    assert row.article_section == "Article 14.11"
    # Citation invariant: the verbatim snippet must appear in its raw context.
    assert row.verbatim_snippet in row.raw_context
    assert row.served_by == "taped-reference"


def test_no_commitment_row_cites_absence_without_fabrication(p6i5):
    """A non-RCEP/CPTPP economy still gets a P6-I5 ROW so the Provisions table +
    CSV match the scored indicators shown on the Score tab (#UI-p6i5). It cites no
    treaty (empty snippet, no law name), is score-1, and carries the absence marker
    so it never counts as discovered evidence in the recall metric."""
    score = score_commitments(p6i5, None)
    row = no_commitment_row("IN", p6i5, score)
    assert row.indicator_id == "P6-I5"
    assert row.economy == "IN"
    assert row.rdtii_score is None  # stamped by the pillar scorer downstream, not here
    assert row.verbatim_snippet == "" and row.law_name == ""  # nothing fabricated
    assert row.discovery_tag is DiscoveryTag.KNOWN
    assert row.needs_verification is True
    assert row.served_by == ABSENCE_SERVED_BY  # excluded from gold-recall like any absence


@pytest.mark.parametrize("country", ["SG", "AU", "MY"])
def test_curated_records_load_and_are_binding(country):
    """All three economies are CPTPP parties: the bundled record loads, its quote
    is a real substring of its context, and 6.5 scores 0 (open)."""
    cset = load_commitments(country)
    assert cset is not None, f"{country} commitments must be bundled"
    assert cset.indicator == "P6-I5"
    assert cset.binding(), f"{country} must record >=1 binding commitment"
    for c in cset.commitments:
        assert c.verbatim_excerpt in c.context  # checkable quote
    spec = load_indicator_registry().get("P6-I5")
    assert score_commitments(spec, cset).score == 0.0
