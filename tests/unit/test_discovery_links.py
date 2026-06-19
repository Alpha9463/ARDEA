"""HTML link extraction + link classification used by the discovery agent."""

from __future__ import annotations

from ardea.pipeline.discovery import DiscoveryAgent, extract_links

HTML = """
<a href="/Act/PDPA2012">Personal Data Protection Act 2012</a>
<a href="contact">Contact us</a>
<a href="https://other.gov.sg/cybersecurity-act">Cybersecurity Act</a>
<a href="#section">jump</a>
<a href="mailto:x@y.z">email</a>
"""


def test_extract_links_resolves_and_filters() -> None:
    links = extract_links(HTML, "https://sso.agc.gov.sg/browse")
    urls = {u for u, _ in links}
    assert "https://sso.agc.gov.sg/Act/PDPA2012" in urls
    assert "https://sso.agc.gov.sg/contact" in urls
    assert "https://other.gov.sg/cybersecurity-act" in urls
    assert not any("#section" in u or u.startswith("mailto:") for u in urls)


def test_law_link_classification() -> None:
    kws = {"cross-border", "personal data"}
    is_law = DiscoveryAgent._is_law_link
    # path hint
    assert is_law("Personal Data Protection Act 2012", "https://sso.agc.gov.sg/Act/PDPA2012", kws)
    # legal word in anchor
    assert is_law("Cybersecurity Act", "https://x.gov.sg/cyber", kws)
    # "Contact us" must NOT match on the substring "act"
    assert not is_law("Contact us", "https://sso.agc.gov.sg/contact", kws)


def test_reference_match() -> None:
    refs = ["personal data protection (transfer) regulations 2021"]
    match = DiscoveryAgent._matches_reference
    assert match("Personal Data Protection (Transfer) Regulations 2021", refs)
    assert not match("Login", refs)
