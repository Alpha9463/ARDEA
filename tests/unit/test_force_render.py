"""#43 — known JS/WAF-gated portals go straight to the real browser.

A bot-walled portal can answer a plain GET with a 200 challenge page — no
exception, so the http-first heuristic would ingest garbage. Hosts listed in
authorities.yaml `force_render_hosts` are rendered browser-first (with a plain
GET as the degradation path); everything else keeps the faster http-first order.
"""

from __future__ import annotations

from ardea.adapters.crawler import PlaywrightCrawler
from ardea.config import load_authorities
from ardea.ports import RawContent


def _crawler(**kw) -> PlaywrightCrawler:
    c = PlaywrightCrawler(respect_robots=False, crawl_delay_s=0.0, **kw)
    return c


def _stub_fetchers(c: PlaywrightCrawler, calls: list[str], *, browser_fails: bool = False):
    def http(url: str) -> RawContent:
        calls.append("http")
        return RawContent(
            url=url, content_type="text/html", text="<html>http</html>", served_via="http"
        )

    def browser(url: str) -> RawContent:
        calls.append("browser")
        if browser_fails:
            raise RuntimeError("chromium unavailable")
        return RawContent(
            url=url, content_type="text/html", text="<html>browser</html>", served_via="browser"
        )

    c._fetch_http = http  # type: ignore[method-assign]
    c._fetch_browser = browser  # type: ignore[method-assign]


def test_forced_host_renders_browser_first_including_subdomains() -> None:
    c = _crawler(force_render_hosts=["sso.agc.gov.sg"])
    calls: list[str] = []
    _stub_fetchers(c, calls)
    raw = c.fetch("https://sso.agc.gov.sg/Act/PDPA2012")
    assert calls == ["browser"] and raw.served_via == "browser"
    calls.clear()
    c.fetch("https://www.sso.agc.gov.sg/Act/PDPA2012")  # subdomain suffix-matches
    assert calls == ["browser"]


def test_unforced_host_keeps_http_first() -> None:
    c = _crawler(force_render_hosts=["sso.agc.gov.sg"])
    calls: list[str] = []
    _stub_fetchers(c, calls)
    raw = c.fetch("https://www.legislation.gov.au/C2004A03712/latest")
    assert calls == ["http"] and raw.served_via == "http"


def test_forced_host_degrades_to_http_when_browser_fails() -> None:
    # A misconfigured allowlist entry must not take a source fully offline.
    c = _crawler(force_render_hosts=["sso.agc.gov.sg"])
    calls: list[str] = []
    _stub_fetchers(c, calls, browser_fails=True)
    raw = c.fetch("https://sso.agc.gov.sg/Act/PDPA2012")
    assert calls == ["browser", "http"] and raw.served_via == "http"


def test_allowlist_ships_in_authorities_yaml() -> None:
    hosts = load_authorities().get("force_render_hosts", [])
    assert "sso.agc.gov.sg" in hosts and "lom.agc.gov.my" in hosts
