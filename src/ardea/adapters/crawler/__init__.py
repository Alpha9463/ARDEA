"""Crawler adapters (L1 fetch).

* ``FixtureCrawler``   — offline: serves saved documents from a local manifest,
                         so the whole pipeline runs without network access.
* ``PlaywrightCrawler``— live: fetches static or JS-rendered pages with a real
                         browser, honouring robots.txt.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import time
from collections.abc import Callable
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
        # Allowlisted scanned-demo URLs are synthetic (no live equivalent — the real
        # portal soft-404s with a 200 HTML body that is not a PDF), so serve the
        # bundled scanned copy directly: that guarantees OCR-in-live runs. The
        # provenance marks it so the demo shows it came from the bundle.
        if url in self._fallback_urls:
            return replace(self._fallback.fetch(url), served_via="bundled_fallback")
        return self._primary.fetch(url)

    def close(self) -> None:
        for crawler in (self._primary, self._fallback):
            getattr(crawler, "close", lambda: None)()


class CachingCrawler:
    """Decorator: cache fetched content on disk, keyed by URL, with a TTL.

    A live crawl is slow (network + politeness delay) and re-fetches the same
    statutes every run. This wrapper persists each fetch and serves it back
    instantly on a re-run (``served_via="cache"``), so re-runs and demos are fast
    and resilient to a flaky portal — without touching the crawl logic it wraps.
    A cache hit skips robots/throttle/network entirely (that is the speed-up).
    """

    def __init__(
        self,
        inner: CrawlerPort,
        cache_dir: Path,
        ttl_s: float = 86400.0,
        *,
        clock: Callable[[], float] = time.time,
    ):
        self._inner = inner
        self._dir = Path(cache_dir)
        self._ttl = ttl_s
        self._clock = clock

    def _path(self, url: str) -> Path:
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
        return self._dir / f"{key}.json"

    def _read(self, url: str) -> RawContent | None:
        path = self._path(url)
        if not path.is_file():
            return None
        try:
            blob = json.loads(path.read_text(encoding="utf-8"))
            if self._ttl > 0 and self._clock() - float(blob.get("cached_at", 0)) > self._ttl:
                return None  # stale
            return RawContent(
                url=blob["url"],
                content_type=blob["content_type"],
                data=base64.b64decode(blob["data"]) if blob.get("data") else b"",
                text=blob.get("text"),
                source_path=blob.get("source_path"),
                # A re-serve reads as "cache" (the speed story), but the meaningful
                # bundled-scan-fallback provenance is preserved across re-runs.
                served_via="bundled_fallback"
                if blob.get("served_via") == "bundled_fallback"
                else "cache",
            )
        except (OSError, json.JSONDecodeError, KeyError, ValueError, AttributeError, TypeError):
            return None  # malformed / legacy / cross-version cache entry -> re-fetch

    def _write(self, raw: RawContent) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        blob = {
            "url": raw.url,
            "content_type": raw.content_type,
            "data": base64.b64encode(raw.data).decode("ascii") if raw.data else "",
            "text": raw.text,
            "source_path": raw.source_path,
            "served_via": raw.served_via,
            "cached_at": self._clock(),
        }
        path = self._path(raw.url)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(blob), encoding="utf-8")
        tmp.replace(path)  # atomic

    def fetch(self, url: str) -> RawContent:
        cached = self._read(url)
        if cached is not None:
            return cached
        raw = self._inner.fetch(url)
        with contextlib.suppress(OSError):  # a cache write failure must not break the crawl
            self._write(raw)
        return raw

    def close(self) -> None:
        getattr(self._inner, "close", lambda: None)()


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
        force_render_hosts: list[str] | None = None,
    ):
        self.respect_robots = respect_robots
        self.timeout_ms = timeout_ms
        self.crawl_delay_s = crawl_delay_s
        self.user_agent = user_agent
        # Hosts that must go STRAIGHT to the real browser (#43): a WAF/JS-gated
        # portal can answer a plain GET with a 200 bot-wall page — no exception,
        # so the http-first heuristic would ingest garbage instead of the statute.
        # Config-driven (authorities.yaml `force_render_hosts:`) so demo-day
        # tuning is a config edit, not a code change.
        self.force_render_hosts = [h.lower().lstrip(".") for h in (force_render_hosts or [])]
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

    def _throttle(self, url: str) -> float:
        """Block until the per-host politeness delay has elapsed; return seconds waited."""
        delay = self._crawl_delay(url)
        if delay <= 0:
            return 0.0
        host = urlparse(url).netloc.lower()
        last = self._last_fetch.get(host)
        waited = 0.0
        if last is not None:
            wait = delay - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
                waited = wait
        self._last_fetch[host] = time.monotonic()
        return waited

    def fetch(self, url: str) -> RawContent:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows fetching: {url}")
        delay = self._crawl_delay(url)
        waited = self._throttle(url)
        if url.lower().endswith(".pdf"):
            raw = self._fetch_pdf(url)
        elif self._force_render(url):
            # Known JS/WAF-gated portal: render in the real browser FIRST (a plain
            # GET can 200 with a bot-wall body, which no exception would catch).
            # Degrade to the plain GET only if the browser itself fails, so a
            # misconfigured allowlist entry can't take a source fully offline.
            try:
                raw = self._fetch_browser(url)
            except Exception:
                raw = self._fetch_http(url)
        else:
            # Server-side fetch first: government legislation text endpoints are
            # server-rendered, so a plain GET is both faster and more complete than a
            # headless browser (the browser actually under-fetched legislation.gov.au's
            # /text). Fall back to a real browser only when the GET fails (blocked UA,
            # JS-gated content, etc.).
            try:
                raw = self._fetch_http(url)
            except Exception:
                raw = self._fetch_browser(url)
        # Annotate the 'good citizen' signals so the demo can show robots compliance
        # + the politeness delay that was applied to this fetch.
        return replace(
            raw, robots_allowed=True, crawl_delay_s=delay, throttle_wait_s=round(waited, 3)
        )

    def _force_render(self, url: str) -> bool:
        host = urlparse(url).netloc.lower().split(":")[0]
        return any(host == h or host.endswith("." + h) for h in self.force_render_hosts)

    def _fetch_pdf(self, url: str) -> RawContent:
        import httpx

        headers = {"User-Agent": self.user_agent}
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            resp.raise_for_status()
            content = resp.content
            # Guard against soft-404s: a portal that returns 200 with an HTML
            # "page not found" body for a .pdf URL must not be treated as a PDF.
            ctype = resp.headers.get("content-type", "").lower()
            if "pdf" not in ctype and not content[:5].startswith(b"%PDF"):
                raise ValueError(f"expected a PDF at {url}, got {ctype or 'unknown'} (soft-404?)")
            return RawContent(
                url=url, content_type="application/pdf", data=content, served_via="http"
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
