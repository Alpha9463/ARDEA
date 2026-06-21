"""On-disk caches: a re-fetch / re-run is served instantly and spends no quota.

These back the speed + free-tier-resilience story: a live crawl and the LLM
mapping of a fixed economy are deterministic, so a second run hits the cache.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ardea.adapters.crawler import CachingCrawler, FixtureCrawler
from ardea.adapters.llm import CachingLlm
from ardea.config import find_repo_root
from ardea.ports import LlmUsage, RawContent

_URL = "https://sso.agc.gov.sg/Act/PDPA2012"


def _fixtures() -> FixtureCrawler:
    return FixtureCrawler(find_repo_root() / "data" / "fixtures")


def test_crawl_cache_hit_miss_and_ttl(tmp_path: Path) -> None:
    clock = [1000.0]
    crawler = CachingCrawler(_fixtures(), tmp_path, ttl_s=100.0, clock=lambda: clock[0])

    miss = crawler.fetch(_URL)
    assert miss.served_via == "fixture"  # first call goes to the inner crawler

    hit = crawler.fetch(_URL)
    assert hit.served_via == "cache"  # second call is served from disk
    assert hit.text == miss.text and hit.content_type == miss.content_type

    clock[0] += 200.0  # past the TTL
    stale = crawler.fetch(_URL)
    assert stale.served_via == "fixture"  # expired -> re-fetched from the inner crawler


def test_crawl_cache_ttl_zero_never_expires(tmp_path: Path) -> None:
    # ttl <= 0 means cached entries never count as stale (the container disables the
    # wrapper entirely to turn caching off, so here a write is always re-served).
    crawler = CachingCrawler(_fixtures(), tmp_path, ttl_s=0.0)
    crawler.fetch(_URL)
    assert crawler.fetch(_URL).served_via == "cache"


class _CountingLlm:
    model_id = "fake-llm-v1"

    def __init__(self) -> None:
        self.calls = 0

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        self.calls += 1
        return {"provisions": [{"indicator_code": "P6-I1"}]}, LlmUsage(
            input_tokens=100, output_tokens=20, model=self.model_id
        )


class _Schema(BaseModel):
    pass


def test_llm_cache_serves_repeat_calls_with_zero_usage(tmp_path: Path) -> None:
    inner = _CountingLlm()
    clock = [1000.0]
    llm = CachingLlm(inner, tmp_path, ttl_s=1000.0, clock=lambda: clock[0])

    payload1, usage1 = llm.structured_generate(system="S", prompt="P", schema=_Schema)
    assert inner.calls == 1 and usage1.input_tokens == 100  # miss -> inner called, real usage

    payload2, usage2 = llm.structured_generate(system="S", prompt="P", schema=_Schema)
    assert inner.calls == 1  # hit -> inner NOT called again
    assert payload2 == payload1
    assert (
        usage2.input_tokens == 0 and usage2.output_tokens == 0
    )  # cache hit spends no tokens/quota

    # A different prompt is a distinct key -> a real call.
    llm.structured_generate(system="S", prompt="OTHER", schema=_Schema)
    assert inner.calls == 2

    clock[0] += 2000.0  # past TTL -> re-calls
    llm.structured_generate(system="S", prompt="P", schema=_Schema)
    assert inner.calls == 3


def test_fixture_crawler_marks_served_via_fixture() -> None:
    raw = _fixtures().fetch(_URL)
    assert isinstance(raw, RawContent)
    assert raw.served_via == "fixture"
    assert raw.robots_allowed is None  # offline: no robots/throttle signals
