"""Discovery agent: portal navigation + reference-chasing + authority gating.

Uses a dict-backed crawler over a tiny in-memory government site so the agent's
behaviour is asserted precisely and offline.
"""

from __future__ import annotations

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import Pillar
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.ports import RawContent

PORTAL = "https://sso.agc.gov.sg/"
ACT = "https://sso.agc.gov.sg/Act/PDPA2012"
REGS = "https://sso.agc.gov.sg/SL/PDPA2012-Transfer-Regs"
BLOG = "https://www.notgov-example.com/pdpa-act"
COMPANIES = "https://sso.agc.gov.sg/Act/CompaniesAct1967"  # not a seed -> reached by portal crawl

SITE = {
    PORTAL: (
        "<h1>Singapore Statutes Online</h1>"
        f'<p><a href="{ACT}">Personal Data Protection Act 2012</a></p>'
        f'<p><a href="{COMPANIES}">Companies Act 1967</a></p>'
        '<p><a href="/login">Login</a></p>'
        f'<p><a href="{BLOG}">PDPA Act third-party commentary</a></p>'
    ),
    COMPANIES: (
        "<h1>Companies Act 1967</h1>"
        "<p>199. A company shall keep accounting records, and the records shall be kept "
        "in Singapore.</p>"
    ),
    ACT: (
        "<h1>Personal Data Protection Act 2012</h1>"
        "<p>26.—(1) An organisation shall not transfer any personal data to a country "
        "outside Singapore except in accordance with requirements prescribed under this Act "
        "to ensure a comparable standard of protection.</p>"
        "<p>26.—(3) The requirements are prescribed in the Personal Data Protection "
        f'(Transfer) Regulations 2021. <a href="{REGS}">Personal Data Protection '
        "(Transfer) Regulations 2021</a></p>"
    ),
    REGS: (
        "<h1>Personal Data Protection (Transfer) Regulations 2021</h1>"
        "<p>9. A transfer is permitted if the individual consents to the transfer and the "
        "recipient provides a comparable standard of protection.</p>"
    ),
}


class DictCrawler:
    def __init__(self, pages: dict[str, str]):
        self.pages = pages
        self.fetched: list[str] = []

    def fetch(self, url: str) -> RawContent:
        self.fetched.append(url)
        if url not in self.pages:
            raise FileNotFoundError(url)
        return RawContent(url=url, content_type="text/html", text=self.pages[url])


@pytest.fixture
def agent_result():
    container = build_container(get_settings())
    crawler = DictCrawler(SITE)
    container.crawler = crawler
    result = DiscoveryAgent(container).run("SG", Pillar.CROSS_BORDER)
    return result, crawler


@pytest.mark.integration
def test_navigates_portal_to_act_and_chases_to_regs(agent_result) -> None:
    result, _ = agent_result
    doc_urls = {d.source_url for d in result.documents}
    # The Act (navigated from the portal) and the Regs (reference-chased) are both found;
    # the portal index itself has no provisions, so it is not a mappable document.
    assert ACT in doc_urls
    assert REGS in doc_urls
    assert PORTAL not in doc_urls


@pytest.mark.integration
def test_regs_reached_by_reference_chasing(agent_result) -> None:
    result, _ = agent_result
    regs_doc = next(d for d in result.documents if d.source_url == REGS)
    assert regs_doc.discovered_via == "reference_chase"


@pytest.mark.integration
def test_provenance_distinguishes_crawl_from_reference_chase(agent_result) -> None:
    # Regression for #9: a portal nav link is a crawl, not a reference chase —
    # the chase tag is reserved for a citation followed from a legal doc's text.
    result, _ = agent_result
    via = {s.url: s.discovered_via for s in result.sources}
    assert via[COMPANIES] == "crawl"  # navigated from the portal index (not a seed)
    assert via[REGS] == "reference_chase"  # cited in the Act's own text


@pytest.mark.integration
def test_non_government_link_is_quarantined_before_fetch(agent_result) -> None:
    result, crawler = agent_result
    blog = next((s for s in result.sources if s.domain == "www.notgov-example.com"), None)
    assert blog is not None
    assert blog.authority_status.value == "quarantined"
    assert BLOG not in crawler.fetched  # gate blocks it before any fetch
