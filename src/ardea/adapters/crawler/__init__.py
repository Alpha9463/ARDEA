"""Crawler adapters (L1 fetch).

* ``FixtureCrawler``   — offline: serves saved documents from a local manifest,
                         so the whole pipeline runs without network access.
* ``PlaywrightCrawler``— live: fetches static or JS-rendered pages with a real
                         browser, honouring robots.txt.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse

from ardea.ports import RawContent

# Identify the crawler honestly to the portals it visits. The robots token is the
# product name government sites match Disallow rules against; the full string is
# sent as the HTTP User-Agent so an administrator can see who we are.
_ROBOTS_AGENT = "ARDEABot"
_USER_AGENT = "ARDEABot/0.1 (+https://github.com/Alpha9463/ARDEA; ESCAP RDTII research crawler)"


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
                url=url, content_type=content_type, data=path.read_bytes(), source_path=source_path
            )
        text = path.read_text(encoding="utf-8")
        return RawContent(url=url, content_type=content_type, text=text, source_path=source_path)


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

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parsed = urlparse(url)
        rp = robotparser.RobotFileParser()
        rp.set_url(f"{parsed.scheme}://{parsed.netloc}/robots.txt")
        try:
            rp.read()
        except Exception:
            return True  # absent/unreachable robots.txt -> allowed
        return rp.can_fetch(_ROBOTS_AGENT, url)

    def _throttle(self, host: str) -> None:
        """Block until at least ``crawl_delay_s`` has passed since this host's last hit."""
        if self.crawl_delay_s <= 0:
            return
        last = self._last_fetch.get(host)
        if last is not None:
            wait = self.crawl_delay_s - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last_fetch[host] = time.monotonic()

    def fetch(self, url: str) -> RawContent:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows fetching: {url}")
        self._throttle(urlparse(url).netloc.lower())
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
            return RawContent(url=url, content_type="application/pdf", data=resp.content)

    def _fetch_http(self, url: str) -> RawContent:
        import httpx

        headers = {"User-Agent": self.user_agent}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
        return RawContent(url=url, content_type="text/html", text=resp.text)

    def _fetch_browser(self, url: str) -> RawContent:
        from playwright.sync_api import sync_playwright  # lazy (extra: crawl)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(user_agent=self.user_agent)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            html = page.content()
            browser.close()
        return RawContent(url=url, content_type="text/html", text=html)
