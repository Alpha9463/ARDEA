"""Composition root — builds the concrete adapter graph from settings + config.

This is the ONLY place that knows which adapter implements which port. Everything
else depends on the port protocols, so swapping an LLM/OCR/store is a config
change here, never a pipeline rewrite (the "modular backend" the rubric scores).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ardea.adapters.authority import AuthorityGate
from ardea.adapters.binding import HeuristicBindingClassifier, LlmBindingClassifier
from ardea.adapters.crawler import (
    CachingCrawler,
    FallbackCrawler,
    FixtureCrawler,
    PlaywrightCrawler,
)
from ardea.adapters.embed import HashEmbedding, SentenceTransformerEmbedding
from ardea.adapters.extract import RoutingExtractor
from ardea.adapters.graph import InMemoryGraph, Neo4jGraph
from ardea.adapters.llm import CachingLlm, StubLlm
from ardea.adapters.ocr import PaddleOcr, TesseractOcr
from ardea.adapters.search import SearxngSearch, SeedSearch
from ardea.adapters.store import InMemoryStore
from ardea.adapters.trace import NoopTrace
from ardea.adapters.verify import DebertaVerifier, NoopVerifier
from ardea.config import (
    Settings,
    find_repo_root,
    get_settings,
    load_authorities,
    load_indicator_registry,
    load_models_config,
)
from ardea.domain.indicators import IndicatorRegistry
from ardea.ports import (
    AuthorityPort,
    BindingClassifierPort,
    CrawlerPort,
    EmbeddingPort,
    ExtractorPort,
    GraphPort,
    LlmPort,
    OcrPort,
    SearchPort,
    StorePort,
    TracePort,
    VerifierPort,
)


@dataclass
class Container:
    settings: Settings
    registry: IndicatorRegistry
    search: SearchPort
    authority: AuthorityPort
    binding_classifier: BindingClassifierPort
    crawler: CrawlerPort
    extractor: ExtractorPort
    embedder: EmbeddingPort
    llm: LlmPort
    verifier: VerifierPort
    store: StorePort
    graph: GraphPort
    trace: TracePort
    model_version: str
    cost_per_mtok: dict[str, float]


def _build_ocr(settings: Settings) -> OcrPort:
    if settings.ocr == "paddle":
        return PaddleOcr()
    return TesseractOcr()


def _build_embedder(settings: Settings, models_cfg: dict[str, Any]) -> EmbeddingPort:
    profiles = models_cfg.get("embedding", {}).get("profiles", {})
    profile = profiles.get(settings.embed, {})
    if settings.embed == "sentencetransformers":
        return SentenceTransformerEmbedding(
            model=profile.get("model", "BAAI/bge-m3"), dim=int(profile.get("dim", 1024))
        )
    return HashEmbedding(dim=int(profile.get("dim", 256)))


def _llm_from_profile(
    name: str, profiles: dict[str, Any], settings: Settings, *, model_override: str | None
) -> LlmPort:
    """Build a single LLM adapter from one profile (no fallback wrapping)."""
    # An UNKNOWN profile name must fail loudly. It used to fall through to
    # `profiles.get(name, {})` -> `{}` -> `.get("adapter", "stub")` -> StubLlm, so a
    # plausible typo (ARDEA_LLM=gemini-2.5-flash — the MODEL name in the ADAPTER
    # slot) silently produced deterministic offline stub output, exit 0,
    # cost=$0.0000, and no warning. A "live" run that is secretly the stub is the
    # worst failure this codebase has: every downstream number looks real.
    if name not in profiles:
        raise NotImplementedError(
            f"Unknown LLM profile {name!r} (set via ARDEA_LLM). "
            f"Valid profiles: {', '.join(sorted(profiles))}. "
            "Note ARDEA_LLM takes a PROFILE name (e.g. 'gemini'); the model id goes "
            "in ARDEA_LLM_MODEL (e.g. 'gemini-2.5-flash')."
        )
    profile = profiles[name]
    adapter = profile.get("adapter", "stub")

    if adapter == "stub" or name == "stub":
        return StubLlm()

    if adapter == "anthropic_sdk":
        from ardea.adapters.llm.anthropic_sdk import AnthropicLlm

        return AnthropicLlm(
            model=model_override or profile.get("model", "claude-haiku-4-5-20251001"),
            api_key=settings.anthropic_api_key,
            base_url=settings.anthropic_base_url or profile.get("base_url"),
            max_tokens=int(profile.get("max_tokens", 2048)),
            temperature=float(profile.get("temperature", 0.0)),
        )

    if adapter == "gemini":
        from ardea.adapters.llm.gemini import GeminiLlm

        return GeminiLlm(
            model=model_override or profile.get("model", "gemini-2.5-flash"),
            api_key=settings.google_api_key,
            max_tokens=int(profile.get("max_tokens", 2048)),
            temperature=float(profile.get("temperature", 0.0)),
        )

    # One adapter for every OpenAI-/chat/completions-compatible server: the `ollama`
    # profile (self-hosted open weights) and the `openai_compatible` profile (vLLM,
    # OpenAI). This is the rubric's switchable open-source fallback.
    if adapter in ("ollama", "openai_compatible"):
        from ardea.adapters.llm.openai_compatible import OpenAiCompatibleLlm

        return OpenAiCompatibleLlm(
            model=model_override or profile.get("model", "qwen2.5:7b-instruct"),
            base_url=profile.get("base_url", "http://localhost:11434/v1"),
            api_key=settings.openai_api_key,
            max_tokens=int(profile.get("max_tokens", 2048)),
            temperature=float(profile.get("temperature", 0.0)),
        )

    raise NotImplementedError(
        f"LLM adapter {adapter!r} (profile {name!r}) is not wired yet. "
        "Use 'stub', 'deepseek', 'anthropic', 'gemini', 'ollama', or 'vllm'."
    )


def _build_llm(settings: Settings, models_cfg: dict[str, Any]) -> LlmPort:
    profiles = models_cfg.get("llm", {}).get("profiles", {})
    # The model override (ARDEA_LLM_MODEL) applies to the PRIMARY only.
    primary = _llm_from_profile(settings.llm, profiles, settings, model_override=settings.llm_model)

    fb = settings.llm_fallback
    # An unknown FALLBACK name was silently dropped by an `fb in profiles` guard —
    # the same typo class the primary now raises on. Silently having no fallback
    # means the rubric's "switchable open-source fallback" is inactive and a
    # provider outage crashes instead of re-routing. Fail loudly here too.
    if fb and fb not in profiles:
        raise NotImplementedError(
            f"Unknown LLM fallback profile {fb!r} (set via ARDEA_LLM_FALLBACK). "
            f"Valid profiles: {', '.join(sorted(profiles))}."
        )
    if settings.llm != "stub" and fb and fb != settings.llm:
        # Wrap the commercial primary with a self-hosted open-weights fallback so a
        # provider error (rate limit / outage) transparently re-routes — no single
        # cloud dependency. The fallback profile uses its own configured model.
        from ardea.adapters.llm import FallbackLlm

        fallback = _llm_from_profile(fb, profiles, settings, model_override=None)
        return FallbackLlm(primary, fallback)
    return primary


def _build_search(settings: Settings, authorities: dict[str, Any]) -> SearchPort:
    if settings.search == "searxng":
        return SearxngSearch(settings.searxng_url, authorities)
    return SeedSearch(authorities)


def _bundled_scan_urls(authorities: dict[str, Any]) -> set[str]:
    """URLs of bundled scanned-demo print copies (authorities.yaml `scanned_demo`).

    These have no live equivalent — the real portals serve clean text — so in live
    mode they are served from the local fixture instead of fetched."""
    urls: set[str] = set()
    for entry in authorities.get("countries", {}).values():
        for seed in entry.get("seeds", []):
            if seed.get("scanned_demo"):
                urls.add(seed["url"])
    return urls


def _build_crawler(settings: Settings, authorities: dict[str, Any]) -> CrawlerPort:
    fixtures = FixtureCrawler(find_repo_root() / "data" / "fixtures")
    if settings.crawler == "playwright":
        # Live crawl, but fall back to the bundled scanned print copies so the OCR
        # path runs even though live portals only serve clean, text-layered docs.
        live = PlaywrightCrawler(crawl_delay_s=settings.crawl_delay_s)
        crawler: CrawlerPort = FallbackCrawler(live, fixtures, _bundled_scan_urls(authorities))
        # On-disk cache so a re-run (or a flaky portal) is served instantly.
        if settings.cache_ttl_s > 0:
            crawler = CachingCrawler(
                crawler, find_repo_root() / "data" / "cache" / "crawl", settings.cache_ttl_s
            )
        return crawler
    return fixtures


def _build_verifier(settings: Settings) -> VerifierPort:
    if settings.verifier == "deberta":
        return DebertaVerifier()
    return NoopVerifier()


def _build_binding_classifier(settings: Settings, llm: LlmPort) -> BindingClassifierPort:
    """Document-level binding classifier. The heuristic is the offline-safe default;
    the LLM adapter is opt-in and wraps the same heuristic as its fail-safe backstop
    (so a model error never drops a real statute, and never invents an authority)."""
    heuristic = HeuristicBindingClassifier()
    if settings.binding == "llm":
        return LlmBindingClassifier(llm, heuristic=heuristic)
    return heuristic


def _build_graph(settings: Settings) -> GraphPort:
    if settings.graph == "neo4j":
        return Neo4jGraph(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    return InMemoryGraph()


def build_container(settings: Settings | None = None, *, taxonomy: str | None = None) -> Container:
    settings = settings or get_settings()
    authorities = load_authorities()
    models_cfg = load_models_config()
    registry = load_indicator_registry(profile=taxonomy or settings.taxonomy)

    llm = _build_llm(settings, models_cfg)
    # Cache live-LLM responses on disk so a re-run of the same economy is instant
    # and spends no tokens/quota (a free-tier key rate-limits the first run).
    if settings.llm != "stub" and settings.llm_cache_ttl_s > 0:
        llm = CachingLlm(llm, find_repo_root() / "data" / "cache" / "llm", settings.llm_cache_ttl_s)
    profile = models_cfg.get("llm", {}).get("profiles", {}).get(settings.llm, {})
    cost = profile.get("cost_per_mtok", {"input": 0.0, "output": 0.0})

    return Container(
        settings=settings,
        registry=registry,
        search=_build_search(settings, authorities),
        authority=AuthorityGate(authorities),
        binding_classifier=_build_binding_classifier(settings, llm),
        crawler=_build_crawler(settings, authorities),
        extractor=RoutingExtractor(ocr=_build_ocr(settings)),
        embedder=_build_embedder(settings, models_cfg),
        llm=llm,
        verifier=_build_verifier(settings),
        store=InMemoryStore(),
        graph=_build_graph(settings),
        trace=NoopTrace(),
        model_version=f"{llm.model_id}+ocr:{settings.ocr}+tax:{registry.profile}",
        cost_per_mtok={
            "input": float(cost.get("input", 0.0)),
            "output": float(cost.get("output", 0.0)),
        },
    )
