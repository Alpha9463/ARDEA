"""Corpus enrichment raises indicator recall (issue #14).

The offline fixtures now carry the real gold statutes that cover indicators the
engine previously missed — local-storage, data-localisation, retention and
dedicated-cybersecurity provisions — so recall climbs toward the Round 1 gold set
while citation fidelity stays 100%.
"""

from __future__ import annotations

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import Pillar, ReviewStatus
from ardea.pipeline import run_pipeline


@pytest.mark.integration
@pytest.mark.parametrize(
    ("country", "pillar", "indicator", "law_fragment"),
    [
        ("SG", Pillar.CROSS_BORDER, "P6-I2", "CoA1967"),  # Companies Act s199 — kept in Singapore
        ("SG", Pillar.DOMESTIC, "P7-I2", "CA2018"),  # Cybersecurity Act — CII
        ("AU", Pillar.CROSS_BORDER, "P6-I1", "C2012A00063"),  # My Health Records — localisation
        ("MY", Pillar.DOMESTIC, "P7-I3", "Act53"),  # Income Tax Act s82 — retention
        ("MY", Pillar.DOMESTIC, "P7-I2", "Act854"),  # Cyber Security Act 2024
    ],
)
def test_enriched_gold_provision_is_covered(
    country: str, pillar: Pillar, indicator: str, law_fragment: str
) -> None:
    result = run_pipeline(build_container(get_settings()), country, pillar)

    hits = [r for r in result.rows if r.indicator_id == indicator and law_fragment in r.source_url]
    assert hits, f"expected {indicator} covered by a {law_fragment} provision"

    # every exported mapping stays verbatim-verified — recall must never cost fidelity
    for vm in result.verified:
        if vm.status is not ReviewStatus.REJECTED:
            assert vm.verbatim_ok
