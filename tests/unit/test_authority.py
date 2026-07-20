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


def test_foreign_government_domain_quarantined() -> None:
    # A government TLD is only authoritative for ITS OWN economy. Live SearXNG
    # discovery surfaces foreign government portals (US NIH, Australian DFAT,
    # Philippine PIDS) on an SG run; each passes "is this a .gov domain" but is
    # not Singaporean law, so the gate must reject them.
    gate = _gate()
    for url in (
        "https://www.dfat.gov.au/trade/electricity",
        "https://www.state.gov/reports/data",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC123456/",
        "https://pidswebs.pids.gov.ph/CDN/document.pdf",
    ):
        verdict = gate.judge(url, "SG")
        assert verdict.status is AuthorityStatus.QUARANTINED, url
        assert verdict.reason.startswith("foreign_government_domain"), url


def test_foreign_domain_is_authoritative_for_its_own_country() -> None:
    # The same host the SG run must reject is legitimate on an AU run.
    verdict = _gate().judge("https://www.dfat.gov.au/trade/electricity", "AU")
    assert verdict.status is AuthorityStatus.AUTHORITATIVE


def test_country_with_multiple_gov_suffixes_accepts_all_of_them() -> None:
    # TH has both ".gov.th" and ".go.th"; IN has ".gov.in" and ".nic.in".
    gate = _gate()
    assert gate.judge("https://mdes.go.th/policy", "TH").status is AuthorityStatus.AUTHORITATIVE
    assert gate.judge("https://meity.gov.in/acts", "IN").status is AuthorityStatus.AUTHORITATIVE
    assert gate.judge("https://indiacode.nic.in/handle/1", "IN").status is (
        AuthorityStatus.AUTHORITATIVE
    )


def test_exact_binding_seed_url_beats_broader_guidance_host() -> None:
    # ojk.go.id has a broad `binding: false` financial-authority host seed, but the
    # specific OJK regulation URL is `binding: true` legislation — the exact-URL
    # match must win so the sectoral statute is not shadowed to guidance.
    gate = _gate()
    portal = gate.judge("https://ojk.go.id/", "ID")
    assert portal.binding is Binding.GUIDANCE  # broad host stays guidance
    reg = gate.judge("https://ojk.go.id/en/pojk-11-2022-it-banks", "ID")
    assert reg.status is AuthorityStatus.AUTHORITATIVE
    assert reg.binding is Binding.BINDING
    assert reg.reason == "matched_seed_url"


def test_exact_seed_url_match_is_slash_insensitive() -> None:
    gate = _gate()
    assert (
        gate.judge("https://ojk.go.id/en/pojk-11-2022-it-banks/", "ID").binding is Binding.BINDING
    )
