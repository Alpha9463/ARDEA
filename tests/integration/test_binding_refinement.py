"""Document-level binding refinement: a policy paper on a government law domain is
kept as context but NEVER cited as primary law.

These tests drive the whole DiscoveryAgent (authority gate -> crawl -> extract ->
chunk -> binding refinement -> mappable-document gate) and assert the citation
outcome, so they FAIL on the pre-refinement code, where the gate trusted the
DOMAIN-level authority verdict:

    if is_legal and relevant and verdict.binding is Binding.BINDING:  # old

On that code a strategy paper / guideline hosted on a ``.gov`` law domain is
BINDING (host match) + is_legal (numbered sections) + relevant (pillar keyword),
so it is appended to ``result.documents`` and gets cited — the exact live leak
(78/79 AU-P7 rows cited a cyber-security STRATEGY as the law). After the fix the
document-level classifier demotes it to GUIDANCE and it is excluded, while a real
statute on the same kind of domain is still cited.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.parse import urlparse

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import AuthorityStatus, Binding, DiscoveredSource, Pillar
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.ports import RawContent

# --- a tiny controlled government "site": one real statute, one strategy paper ---
# Both hosts are in the AU authority registry `domains`, so the AuthorityGate judges
# BOTH as BINDING at the domain level — the leak the document classifier must fix.
STATUTE_URL = "https://www.legislation.gov.au/C2099A00001/latest"  # instrument-id path
STRATEGY_URL = "https://www.homeaffairs.gov.au/cyber/2099-cyber-security-strategy"

# Same is_legal structure (a "7.—(1)" provision) and the SAME pillar keyword in
# both, so relevance is identical and the ONLY thing separating them is binding.
_PROVISION = (
    "7.—(1) {who} critical information infrastructure and must coordinate incident "
    "response and cyber security across the economy in a manner that is not less than "
    "the prescribed standard."
)
SITE = {
    STATUTE_URL: (
        "<title>Cyber Resilience Act 2099</title><h1>Cyber Resilience Act 2099</h1>"
        f"<p>{_PROVISION.format(who='A responsible entity for')}</p>"
    ),
    STRATEGY_URL: (
        "<title>2099 Cyber Security Strategy</title><h1>2099 Cyber Security Strategy</h1>"
        f"<p>{_PROVISION.format(who='The Government will strengthen')}</p>"
    ),
}


class _DictSearch:
    """SearchPort seeding exactly the two URLs under test (no registry noise)."""

    def __init__(self, urls: list[str]):
        self._urls = urls

    def seeds(self, country: str) -> list[DiscoveredSource]:
        return [
            DiscoveredSource(
                url=u,
                domain=urlparse(u).netloc.lower(),
                country=country.upper(),
                authority_status=AuthorityStatus.AUTHORITATIVE,
                discovered_via="seed",
            )
            for u in self._urls
        ]

    def search(self, query: str, country: str, limit: int = 10) -> list[str]:
        return []


class _DictCrawler:
    def __init__(self, pages: dict[str, str], *, ctype: str = "text/html"):
        self.pages = pages
        self.ctype = ctype
        self.fetched: list[str] = []

    def fetch(self, url: str) -> RawContent:
        self.fetched.append(url)
        page = self.pages[url]
        if isinstance(page, RawContent):
            return page
        return RawContent(url=url, content_type=self.ctype, text=page)


def _run(site, seed_urls):
    container = build_container(get_settings())
    container.search = _DictSearch(seed_urls)
    container.crawler = _DictCrawler(site)
    return DiscoveryAgent(container).run("AU", Pillar.DOMESTIC)


@pytest.mark.integration
def test_strategy_paper_on_gov_domain_is_not_cited_but_the_statute_is() -> None:
    result = _run(SITE, [STATUTE_URL, STRATEGY_URL])
    doc_urls = {d.source_url for d in result.documents}

    # The real Act (BINDING via its instrument-id URL) is cited — proves relevance
    # + is_legal + the binding path all fire, so the strategy's exclusion below is
    # attributable to binding alone, not to a broken pipeline.
    assert STATUTE_URL in doc_urls

    # THE LEAK: the strategy paper, though on a government law domain and structurally
    # legal + relevant, is NOT a mappable document. FAILS on the old domain-level gate.
    assert STRATEGY_URL not in doc_urls


@pytest.mark.integration
def test_demoted_strategy_is_retained_as_guidance_context() -> None:
    result = _run(SITE, [STATUTE_URL, STRATEGY_URL])
    by_url = {s.url: s for s in result.sources}

    # It is still AUTHORITATIVE (a real government source we crawled) and kept in the
    # discovery log — "context, not citation" — but its binding is demoted to GUIDANCE.
    strat = by_url[STRATEGY_URL]
    assert strat.authority_status is AuthorityStatus.AUTHORITATIVE
    assert strat.binding is Binding.GUIDANCE

    # The statute stays BINDING.
    assert by_url[STATUTE_URL].binding is Binding.BINDING


# ---------------------------------------------------------------------------
# The same assertion over the REAL cached bytes that produced the live leaks.
# ---------------------------------------------------------------------------
_CACHE = Path(__file__).resolve().parents[2] / "data" / "cache" / "crawl"
# (url, cache file) — the three leak documents + one statute as the positive control.
_REAL = {
    "AU_STRATEGY": ("45c4ab8d7314d05666c551973fa9a0df.json", False),
    "MY_GUIDELINES": ("2b56bcd600671088cb4276dc240c0cd4.json", False),
    "MY_CODE_OF_PRACTICE": ("0f951f1dc05f255b6599dc7dc59f599d.json", False),
    "SG_PDPA_STATUTE": ("2ed90b020f894cf038a1d7d8077c5752.json", True),
}


def _cache_raw(fname: str) -> RawContent:
    entry = json.loads((_CACHE / fname).read_text(encoding="utf-8"))
    data = base64.b64decode(entry["data"]) if entry.get("data") else b""
    return RawContent(
        url=entry["url"],
        content_type=entry.get("content_type", "application/pdf"),
        data=data,
        text=entry.get("text"),
    )


@pytest.mark.integration
def test_real_cached_leaks_demoted_statute_kept() -> None:
    """Extract each real cached document and refine its binding through the shipped
    classifier — the leaks demote to GUIDANCE, the statute stays BINDING."""
    pytest.importorskip("fitz")  # PyMuPDF — native-PDF extraction (extra: extract)
    missing = [f for f, _ in _REAL.values() if not (_CACHE / f).exists()]
    if missing:
        pytest.skip("offline crawl cache not present")

    from ardea.adapters.binding import HeuristicBindingClassifier
    from ardea.adapters.extract import RoutingExtractor

    extractor = RoutingExtractor(ocr=None)
    classifier = HeuristicBindingClassifier()
    for name, (fname, is_statute) in _REAL.items():
        doc = extractor.extract(_cache_raw(fname), "XX")
        verdict = classifier.classify(title=doc.title, url=doc.source_url, text=doc.text)
        if is_statute:
            assert verdict.binding is Binding.BINDING, f"{name} ({doc.title!r}) should stay BINDING"
        else:
            assert verdict.binding is Binding.GUIDANCE, (
                f"{name} ({doc.title!r}) must be demoted to GUIDANCE, got {verdict.binding}"
            )
