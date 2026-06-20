"""Offline-testable parts of the live discovery path (issue #15).

The live crawl itself hits real government portals and cannot run in CI, but its
politeness/safety logic is pure and is tested here: SearXNG result filtering to
government sources, the robots User-Agent token, and per-host rate limiting.
"""

from __future__ import annotations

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


def test_crawler_matches_robots_against_its_named_agent(monkeypatch) -> None:
    seen: dict[str, str] = {}

    class _FakeRP:
        def set_url(self, _: str) -> None:
            pass

        def read(self) -> None:
            pass

        def can_fetch(self, agent: str, url: str) -> bool:
            seen["agent"] = agent
            return True

    monkeypatch.setattr(robotparser, "RobotFileParser", _FakeRP)
    assert PlaywrightCrawler()._allowed("https://www.legislation.gov.au/x")
    assert seen["agent"] == _ROBOTS_AGENT
    assert _ROBOTS_AGENT in _USER_AGENT  # the HTTP UA carries the same product token


def test_crawler_respects_robots_disabled() -> None:
    assert PlaywrightCrawler(respect_robots=False)._allowed("https://anything/x")


def test_crawler_rate_limits_repeated_hits_to_same_host(monkeypatch) -> None:
    import ardea.adapters.crawler as crawler_mod

    slept: list[float] = []
    monkeypatch.setattr(crawler_mod.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(crawler_mod.time, "monotonic", lambda: 100.0)  # freeze the clock

    crawler = PlaywrightCrawler(crawl_delay_s=1.0)
    crawler._throttle("sso.agc.gov.sg")  # first hit: records, no wait
    assert slept == []
    crawler._throttle("sso.agc.gov.sg")  # same host, no time passed: must wait the full delay
    assert slept == [1.0]
    crawler._throttle("lom.agc.gov.my")  # a different host is not penalised by the first
    assert slept == [1.0]


def test_text_endpoints_resolves_legislation_gov_au_landing() -> None:
    from ardea.pipeline.discovery import text_endpoints

    assert text_endpoints("https://www.legislation.gov.au/C2004A03712/latest") == [
        "https://www.legislation.gov.au/C2004A03712/latest/text"
    ]
    assert text_endpoints("https://www.legislation.gov.au/") == []  # homepage, no /text
    assert text_endpoints("https://sso.agc.gov.sg/Act/PDPA2012") == []  # other portal


def test_crawler_prefers_http_and_skips_browser_when_it_succeeds(monkeypatch) -> None:
    from ardea.ports import RawContent

    crawler = PlaywrightCrawler(crawl_delay_s=0)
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

    crawler = PlaywrightCrawler(crawl_delay_s=0)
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
