"""Offline-testable parts of the live discovery path (issue #15).

The live crawl itself hits real government portals and cannot run in CI, but its
politeness/safety logic is pure and is tested here: SearXNG result filtering to
government sources, the robots User-Agent token, and per-host rate limiting.
"""

from __future__ import annotations

from typing import ClassVar
from urllib import robotparser

import httpx

from ardea.adapters.crawler import _ROBOTS_AGENT, _USER_AGENT, PlaywrightCrawler
from ardea.adapters.search import SearxngSearch

_AUTHORITIES = {
    "countries": {
        "SG": {"seeds": [{"url": "https://sso.agc.gov.sg/", "binding": True}]},
    }
}


class _FakeResp:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, object]:
        return self._payload


class _FakeClient:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def __enter__(self) -> _FakeClient:
        return self

    def __exit__(self, *_: object) -> bool:
        return False

    def get(self, url: str, params: dict[str, str] | None = None) -> _FakeResp:
        return _FakeResp(self._payload)


def test_searxng_filters_results_to_government_sources(monkeypatch) -> None:
    payload = {
        "results": [
            {"url": "https://sso.agc.gov.sg/Act/PDPA2012"},  # authority domain
            {"url": "https://www.pdpc.gov.sg/guidelines"},  # other .gov.
            {"url": "https://en.wikipedia.org/wiki/PDPA"},  # not government -> dropped
            {"url": "https://lawfirm.example.com/pdpa"},  # not government -> dropped
        ]
    }
    monkeypatch.setattr(httpx, "Client", lambda **_: _FakeClient(payload))

    urls = SearxngSearch("http://localhost:8888", _AUTHORITIES).search("pdpa", "SG")
    assert urls == [
        "https://sso.agc.gov.sg/Act/PDPA2012",
        "https://www.pdpc.gov.sg/guidelines",
    ]


def test_searxng_falls_back_to_raw_results_when_no_gov_match(monkeypatch) -> None:
    payload = {"results": [{"url": "https://example.com/a"}, {"url": "https://example.org/b"}]}
    monkeypatch.setattr(httpx, "Client", lambda **_: _FakeClient(payload))

    urls = SearxngSearch("http://localhost:8888", _AUTHORITIES).search("x", "SG")
    assert urls == ["https://example.com/a", "https://example.org/b"]  # never returns empty


def _robots(text: str):
    rp = robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def test_crawler_obeys_robots_rules_under_its_named_agent(monkeypatch) -> None:
    crawler = PlaywrightCrawler()
    # SSO-style: everything allowed except /search, matched against "*".
    monkeypatch.setattr(
        crawler, "_robots_for", lambda url: _robots("user-agent: *\ndisallow: /search")
    )
    assert crawler._allowed("https://sso.agc.gov.sg/Act/PDPA2012")
    assert not crawler._allowed("https://sso.agc.gov.sg/search?q=x")
    assert _ROBOTS_AGENT in _USER_AGENT  # the HTTP UA still names the bot


def test_crawler_treats_blocked_robots_as_allowed(monkeypatch) -> None:
    # A WAF that 403s robots.txt (None parser) must not be read as "disallow all".
    crawler = PlaywrightCrawler()
    monkeypatch.setattr(crawler, "_robots_for", lambda url: None)
    assert crawler._allowed("https://sso.agc.gov.sg/Act/PDPA2012")


def test_crawler_respects_robots_disabled() -> None:
    assert PlaywrightCrawler(respect_robots=False)._allowed("https://anything/x")


def test_crawler_honours_robots_crawl_delay(monkeypatch) -> None:
    crawler = PlaywrightCrawler(crawl_delay_s=1.0)
    monkeypatch.setattr(
        crawler, "_robots_for", lambda url: _robots("user-agent: *\ncrawl-delay: 6")
    )
    # the site asks 6s, our floor is 1s -> the larger wins
    assert crawler._crawl_delay("https://sso.agc.gov.sg/Act/PDPA2012") == 6.0


def test_crawler_rate_limits_repeated_hits_to_same_host(monkeypatch) -> None:
    import ardea.adapters.crawler as crawler_mod

    slept: list[float] = []
    monkeypatch.setattr(crawler_mod.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(crawler_mod.time, "monotonic", lambda: 100.0)  # freeze the clock

    crawler = PlaywrightCrawler(crawl_delay_s=1.0, respect_robots=False)  # no robots fetch
    crawler._throttle("https://sso.agc.gov.sg/a")  # first hit: records, no wait
    assert slept == []
    crawler._throttle("https://sso.agc.gov.sg/b")  # same host, no time passed: waits the delay
    assert slept == [1.0]
    crawler._throttle("https://lom.agc.gov.my/a")  # a different host is not penalised
    assert slept == [1.0]


def test_text_endpoints_resolves_legislation_gov_au_landing() -> None:
    from ardea.pipeline.discovery import text_endpoints

    assert text_endpoints("https://www.legislation.gov.au/C2004A03712/latest") == [
        "https://www.legislation.gov.au/C2004A03712/latest/text"
    ]
    assert text_endpoints("https://www.legislation.gov.au/") == []  # homepage, no /text


def test_text_endpoints_resolves_sso_act_to_pdf_view() -> None:
    from ardea.pipeline.discovery import text_endpoints

    # SSO's HTML drops the provisions; the ?ViewType=Pdf view is the clean source.
    assert text_endpoints("https://sso.agc.gov.sg/Act/PDPA2012") == [
        "https://sso.agc.gov.sg/Act/PDPA2012?ViewType=Pdf"
    ]
    assert text_endpoints("https://sso.agc.gov.sg/Act/PDPA2012?ViewType=Pdf") == []  # already pdf
    assert text_endpoints("https://sso.agc.gov.sg/") == []  # homepage, not an Act path


def test_crawler_routes_pdf_response_by_content_type(monkeypatch) -> None:
    from ardea.adapters.crawler import PlaywrightCrawler

    class _Resp:
        status_code = 200
        content = b"%PDF-1.7 fake"
        text = "<html>not used</html>"
        headers: ClassVar[dict[str, str]] = {"content-type": "application/pdf"}

        def raise_for_status(self) -> None:
            pass

    class _Client:
        def __init__(self, **_: object) -> None:
            pass

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *_: object) -> bool:
            return False

        def get(self, url: str) -> _Resp:
            return _Resp()

    monkeypatch.setattr(httpx, "Client", _Client)
    crawler = PlaywrightCrawler(respect_robots=False, crawl_delay_s=0)
    raw = crawler._fetch_http("https://sso.agc.gov.sg/Act/PDPA2012?ViewType=Pdf")
    assert raw.content_type == "application/pdf"  # routed by response type, not URL suffix
    assert raw.data == b"%PDF-1.7 fake"


def test_crawler_prefers_http_and_skips_browser_when_it_succeeds(monkeypatch) -> None:
    from ardea.ports import RawContent

    crawler = PlaywrightCrawler(crawl_delay_s=0, respect_robots=False)
    monkeypatch.setattr(crawler, "_allowed", lambda url: True)
    monkeypatch.setattr(
        crawler, "_fetch_http", lambda url: RawContent(url=url, content_type="text/html", text="OK")
    )

    def _no_browser(url: str) -> RawContent:
        raise AssertionError("browser must not be used when the server-side GET succeeds")

    monkeypatch.setattr(crawler, "_fetch_browser", _no_browser)
    assert crawler.fetch("https://www.legislation.gov.au/x/text").text == "OK"


def test_crawler_falls_back_to_browser_when_http_fails(monkeypatch) -> None:
    from ardea.ports import RawContent

    crawler = PlaywrightCrawler(crawl_delay_s=0, respect_robots=False)
    monkeypatch.setattr(crawler, "_allowed", lambda url: True)

    def _boom(url: str) -> RawContent:
        raise RuntimeError("blocked / JS-gated")

    monkeypatch.setattr(crawler, "_fetch_http", _boom)
    monkeypatch.setattr(
        crawler,
        "_fetch_browser",
        lambda url: RawContent(url=url, content_type="text/html", text="VIA_BROWSER"),
    )
    assert crawler.fetch("https://x/y").text == "VIA_BROWSER"
