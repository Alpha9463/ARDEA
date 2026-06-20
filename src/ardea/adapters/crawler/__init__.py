"""Crawler adapters (L1 fetch).

* ``FixtureCrawler``   — offline: serves saved documents from a local manifest,
                         so the whole pipeline runs without network access.
* ``PlaywrightCrawler``— live: fetches static or JS-rendered pages with a real
                         browser, honouring robots.txt.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse

from ardea.ports import RawContent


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
    """CrawlerPort using Playwright (Chromium). robots.txt-aware."""

    def __init__(self, *, respect_robots: bool = True, timeout_ms: int = 30000):
        self.respect_robots = respect_robots
        self.timeout_ms = timeout_ms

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
        return rp.can_fetch("ARDEA", url)

    def fetch(self, url: str) -> RawContent:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows fetching: {url}")
        if url.lower().endswith(".pdf"):
            import httpx

            with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
                return RawContent(url=url, content_type="application/pdf", data=resp.content)

        from playwright.sync_api import sync_playwright  # lazy (extra: crawl)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
            html = page.content()
            browser.close()
        return RawContent(url=url, content_type="text/html", text=html)
