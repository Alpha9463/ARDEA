"""The authority gate is the whitelist the rubric requires."""

from __future__ import annotations

from ardea.adapters.authority import AuthorityGate
from ardea.config import load_authorities
from ardea.domain.models import AuthorityStatus, Binding


def _gate() -> AuthorityGate:
    return AuthorityGate(load_authorities())


def test_seed_domain_is_authoritative_and_binding() -> None:
    verdict = _gate().judge("https://sso.agc.gov.sg/Act/PDPA2012", "SG")
    assert verdict.status is AuthorityStatus.AUTHORITATIVE
    assert verdict.binding is Binding.BINDING


def test_guidance_seed_is_non_binding() -> None:
    verdict = _gate().judge("https://www.pdpc.gov.sg/guidelines", "SG")
    assert verdict.status is AuthorityStatus.AUTHORITATIVE
    assert verdict.binding is Binding.GUIDANCE


def test_gov_tld_accepted_even_if_not_seeded() -> None:
    verdict = _gate().judge("https://data.gov.sg/some-portal", "SG")
    assert verdict.status is AuthorityStatus.AUTHORITATIVE


def test_non_government_domain_quarantined() -> None:
    verdict = _gate().judge("https://random-blog.example.com/law", "SG")
    assert verdict.status is AuthorityStatus.QUARANTINED
    assert verdict.reason.startswith("non_government_domain")
