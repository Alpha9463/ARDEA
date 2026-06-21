"""The per-request `no_cache` toggle runs fresh: bypass BOTH caches.

Default runs are cached (fast re-runs, no quota); a no_cache request zeroes both
TTLs so the live crawl re-fetches and the AI re-maps for that request only.
"""

from __future__ import annotations

from ardea.adapters.crawler import CachingCrawler
from ardea.adapters.llm import CachingLlm
from ardea.api.app import RunRequest, _settings_for
from ardea.container import build_container


def test_default_request_keeps_caches_enabled() -> None:
    s = _settings_for(RunRequest(country="SG"))
    assert s.cache_ttl_s > 0 and s.llm_cache_ttl_s > 0


def test_no_cache_request_zeroes_both_ttls() -> None:
    s = _settings_for(RunRequest(country="SG", no_cache=True))
    assert s.cache_ttl_s == 0.0 and s.llm_cache_ttl_s == 0.0


def test_no_cache_container_skips_both_cache_wrappers() -> None:
    s = _settings_for(RunRequest(country="SG", no_cache=True))
    # Force the live paths (where caching would otherwise wrap).
    c = build_container(s.model_copy(update={"crawler": "playwright", "llm": "gemini"}))
    assert not isinstance(c.crawler, CachingCrawler)
    assert not isinstance(c.llm, CachingLlm)


def test_cached_run_wraps_when_live() -> None:
    s = _settings_for(RunRequest(country="SG"))  # caches on by default
    c = build_container(s.model_copy(update={"crawler": "playwright", "llm": "gemini"}))
    assert isinstance(c.crawler, CachingCrawler)
    assert isinstance(c.llm, CachingLlm)
