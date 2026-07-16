"""Malaysia NEW-evidence slice (issue #19).

MY is the 20-pt "hard" economy and previously produced 0 NEW evidence — its only
fixture provisions (PDPA s6/s129) are already in the Round 1 registry. It now
surfaces genuine NEW provisions: s130 (exceptions to the cross-border transfer
prohibition, in-Act) and the Personal Data Protection Regulations 2013, reached
by reference-chasing from the PDPA — mirroring the SG Transfer-Regs pattern.
"""

from __future__ import annotations

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import DiscoveryTag, Pillar, ReviewStatus
from ardea.pipeline import run_pipeline


@pytest.mark.integration
def test_my_p6_surfaces_new_evidence() -> None:
    result = run_pipeline(build_container(get_settings()), "MY", Pillar.CROSS_BORDER)

    new = [r for r in result.rows if r.discovery_tag is DiscoveryTag.NEW]
    assert new, "MY P6 should now surface NEW evidence (was 0)"

    # s130 — exceptions to the cross-border transfer prohibition — is NEW (beyond
    # the registry's s6/s129) and citation-verified.
    # Cited to PARAGRAPH precision: the template forbids a bare "Section 130".
    assert any(r.article_section == "Section 130(1)" for r in new)

    # anti-hallucination invariant holds for every exported MY row
    for vm in result.verified:
        if vm.status is not ReviewStatus.REJECTED:
            assert vm.verbatim_ok


@pytest.mark.integration
def test_my_subsidiary_regs_reached_by_reference_chase() -> None:
    # The reference-chaser reaches the Regulations 2013 from the PDPA's cross-reference
    # (visible in any pillar's discovery log).
    p6 = run_pipeline(build_container(get_settings()), "MY", Pillar.CROSS_BORDER)
    assert any(s.discovered_via == "reference_chase" and "PUA-335" in s.url for s in p6.sources), (
        "expected the reference-chaser to reach the Regulations 2013"
    )

    # The Regulations are a security/retention instrument, so their NEW contribution
    # is Pillar 7 (domestic protection), not cross-border — a precise mapper must not
    # force them into a P6 indicator.
    p7 = run_pipeline(build_container(get_settings()), "MY", Pillar.DOMESTIC)
    chased_new = [
        r for r in p7.rows if r.discovery_tag is DiscoveryTag.NEW and "PUA-335" in r.source_url
    ]
    assert chased_new, "expected a NEW provision mapped from the reference-chased Regulations (P7)"
