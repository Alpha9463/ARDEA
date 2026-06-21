"""Crawler adapters (L1 fetch).

* ``FixtureCrawler``   — offline: serves saved documents from a local manifest,
                         so the whole pipeline runs without network access.
* ``PlaywrightCrawler``— live: fetches static or JS-rendered pages with a real
                         browser, honouring robots.txt.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib import robotparser
from urllib.parse import urlparse

from ardea.ports import RawContent

if TYPE_CHECKING:
    from ardea.ports import CrawlerPort

# Identify honestly while staying browser-compatible. Some government portals
# (e.g. Singapore Statutes Online) sit behind a WAF that 403s unknown bot
# User-Agents but serves browsers — even though their robots.txt *allows*
# crawling. A browser-shaped UA with our product token appended passes the WAF
# *and* still names us, and robots.txt rules can still target "ARDEABot".
_ROBOTS_AGENT = "ARDEABot"
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
    "ARDEABot/0.1 (+https://github.com/Alpha9463/ARDEA)"
)


class FixtureCrawler:
    """CrawlerPort serving local fixtures via a ``manifest.json`` (url -> file)."""

    def __init__(self, fixtures_dir: Path):
        self._dir = Path(fixtures_dir)
        self._manifest: dict[str, dict[str, str]] = {}
        manifest_path = self._dir / "manifest.json"
        if manifest_path.is_file():
            self._manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    def fetch(self, url: str) -> RawContent:
        entry = self._manifest.get(url)
        if entry is None:
            raise FileNotFoundError(f"No fixture registered for URL: {url}")
        path = self._dir / entry["file"]
        content_type = entry.get("content_type", "text/plain")
        source_path = str(path)
        if "pdf" in content_type or path.suffix == ".pdf":
            return RawContent(
                url=url,
                content_type=content_type,
                data=path.read_bytes(),
                source_path=source_path,
                served_via="fixture",
            )
        text = path.read_text(encoding="utf-8")
        return RawContent(
            url=url,
            content_type=content_type,
            text=text,
            source_path=source_path,
            served_via="fixture",
        )


class FallbackCrawler:
    """Try a primary (live) crawler, fall back to a secondary for known URLs.

    The live government portals only ever serve clean, text-layered documents, so
    a live crawl never exercises the scanned-PDF → OCR path. A handful of curated
    *image-only* print copies are bundled as local fixtures; this wrapper serves
    those from the fixture crawler when the live fetch of their (synthetic) URL
    fails — so the OCR demo runs in live mode too, while every other URL is fetched
    live as normal. The fallback is scoped to an explicit allowlist so a genuine
    live failure on a real source is never silently masked by a stale fixture.
    """

    def __init__(self, primary: CrawlerPort, fallback: CrawlerPort, fallback_urls: set[str]):
        self._primary = primary
        self._fallback = fallback
        self._fallback_urls = fallback_urls

    def fetch(self, url: str) -> RawContent:
        try:
            return self._primary.fetch(url)
        except Exception:
            if url in self._fallback_urls:
                # Mark the provenance so the demo can show the live fetch failed and
                # we served the bundled scanned copy (the OCR-in-live-mode story).
                return replace(self._fallback.fetch(url), served_via="bundled_fallback")
            raise


class PlaywrightCrawler:
    """CrawlerPort using Playwright (Chromium). robots.txt-aware and polite.

    Honours robots.txt, identifies itself with a descriptive User-Agent, and
    keeps at least ``crawl_delay_s`` between requests to the same host so a live
    crawl of a government portal stays within courteous rate limits.
    """

    def __init__(
        self,
        *,
        respect_robots: bool = True,
        timeout_ms: int = 30000,
        crawl_delay_s: float = 1.0,
        user_agent: str = _USER_AGENT,
    ):
        self.respect_robots = respect_robots
        self.timeout_ms = timeout_ms
        self.crawl_delay_s = crawl_delay_s
        self.user_agent = user_agent
        self._last_fetch: dict[str, float] = {}  # host -> monotonic time of last request
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}  # host -> parsed rules
        # Reused across browser fetches: launching Chromium is ~hundreds of ms, so
        # one long-lived browser/context (instead of one per call) cuts the cost of
        # every JS-gated page after the first. Started lazily on first browser use.
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None

    def _robots_for(self, url: str) -> robotparser.RobotFileParser | None:
        """Fetch + cache the host's robots.txt with our own User-Agent.

        A WAF that 403s the robots.txt endpoint (while serving the public law to
        browsers) must not be read as "disallow all": per RFC 9309 a 4xx robots
        response means no restrictions. 5xx / network errors degrade the same way
        (None = allowed); the per-page fetch still fails safe on real errors.
        """
        host = urlparse(url).netloc.lower()
        if host in self._robots:
            return self._robots[host]
        parser: robotparser.RobotFileParser | None = None
        try:
            import httpx

            resp = httpx.get(
                f"{urlparse(url).scheme}://{host}/robots.txt",
                headers={"User-Agent": self.user_agent},
                timeout=10.0,
                follow_redirects=True,
            )
            if resp.status_code < 400:
                parser = robotparser.RobotFileParser()
                parser.parse(resp.text.splitlines())
        except Exception:
            parser = None
        self._robots[host] = parser
        return parser

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parser = self._robots_for(url)
        return parser is None or parser.can_fetch(_ROBOTS_AGENT, url)

    def _crawl_delay(self, url: str) -> float:
        """The politeness delay: the larger of our floor and the site's Crawl-delay."""
        delay = self.crawl_delay_s
        if self.respect_robots:
            parser = self._robots_for(url)
            robots_delay = parser.crawl_delay(_ROBOTS_AGENT) if parser is not None else None
            if robots_delay is not None:
                delay = max(delay, float(robots_delay))
        return delay

    def _throttle(self, url: str) -> None:
        """Block until the per-host politeness delay has elapsed since the last hit."""
        delay = self._crawl_delay(url)
        if delay <= 0:
            return
        host = urlparse(url).netloc.lower()
        last = self._last_fetch.get(host)
        if last is not None:
            wait = delay - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last_fetch[host] = time.monotonic()

    def fetch(self, url: str) -> RawContent:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows fetching: {url}")
        self._throttle(url)
        if url.lower().endswith(".pdf"):
            return self._fetch_pdf(url)
        # Server-side fetch first: government legislation text endpoints are
        # server-rendered, so a plain GET is both faster and more complete than a
        # headless browser (the browser actually under-fetched legislation.gov.au's
        # /text). Fall back to a real browser only when the GET fails (blocked UA,
        # JS-gated content, etc.).
        try:
            return self._fetch_http(url)
        except Exception:
            return self._fetch_browser(url)

    def _fetch_pdf(self, url: str) -> RawContent:
        import httpx

        headers = {"User-Agent": self.user_agent}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return RawContent(
                url=url, content_type="application/pdf", data=resp.content, served_via="http"
            )

    def _fetch_http(self, url: str) -> RawContent:
        import httpx

        headers = {"User-Agent": self.user_agent}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
        # Route by the RESPONSE type, not just the URL suffix: a "print/PDF view"
        # endpoint (e.g. SSO's ?ViewType=Pdf) returns a clean, segmentable PDF even
        # though the URL has no .pdf suffix.
        if "pdf" in resp.headers.get("content-type", "").lower():
            return RawContent(
                url=url, content_type="application/pdf", data=resp.content, served_via="http"
            )
        return RawContent(url=url, content_type="text/html", text=resp.text, served_via="http")

    def _ensure_browser(self) -> Any:
        """Lazily start (and reuse) a single Chromium context for browser fetches."""
        if self._context is None:
            from playwright.sync_api import sync_playwright  # lazy (extra: crawl)

            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True)
            self._context = self._browser.new_context(user_agent=self.user_agent)
        return self._context

    def _fetch_browser(self, url: str) -> RawContent:
        context = self._ensure_browser()
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            html = page.content()
        finally:
            page.close()
        return RawContent(url=url, content_type="text/html", text=html, served_via="browser")

    def close(self) -> None:
        """Release the reused browser. Safe to call repeatedly / when never started."""
        for obj, stop in ((self._context, "close"), (self._browser, "close"), (self._pw, "stop")):
            try:
                if obj is not None:
                    getattr(obj, stop)()
            except Exception:
                pass
        self._pw = self._browser = self._context = None
