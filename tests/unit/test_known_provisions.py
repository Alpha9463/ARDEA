"""SG known-provisions registry → NEW/KNOWN tagging.

Confirms the populated `data/known_provisions/SG.yaml` makes the distinction real:
a provision in the Round 1 Database tags KNOWN, anything beyond it tags NEW.
"""

from __future__ import annotations

from ardea.config import load_known_provisions
from ardea.domain.models import DiscoveryTag


def test_sg_registry_is_populated() -> None:
    assert len(load_known_provisions("SG")) >= 1


def test_known_provision_tags_known() -> None:
    idx = load_known_provisions("SG")
    # PDPA s26 (cross-border transfer) is in the Round 1 DB; match is tolerant of
    # "Section 26" / "s. 26" / "Art 26" forms.
    assert (
        idx.classify("SG", "Personal Data Protection Act 2012", "Section 26") is DiscoveryTag.KNOWN
    )
    assert idx.classify("SG", "Personal Data Protection Act 2012", "s. 26") is DiscoveryTag.KNOWN


def test_unlisted_provision_tags_new() -> None:
    idx = load_known_provisions("SG")
    # A PDPA section not in the database, and the reference-chased Transfer Regs,
    # are genuinely beyond the sample kit -> NEW.
    assert idx.classify("SG", "Personal Data Protection Act 2012", "Section 13") is DiscoveryTag.NEW
    assert (
        idx.classify("SG", "Personal Data Protection (Transfer) Regulations 2021", "Section 9")
        is DiscoveryTag.NEW
    )
