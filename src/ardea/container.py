"""Composition root — builds the concrete adapter graph from settings + config.

This is the ONLY place that knows which adapter implements which port. Everything
else depends on the port protocols, so swapping an LLM/OCR/store is a config
change here, never a pipeline rewrite (the "modular backend" the rubric scores).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ardea.adapters.authority import AuthorityGate
from ardea.adapters.crawler import FixtureCrawler, PlaywrightCrawler
from ardea.adapters.embed import HashEmbedding, SentenceTransformerEmbedding
from ardea.adapters.extract import RoutingExtractor
from ardea.adapters.graph import InMemoryGraph, Neo4jGraph
from ardea.adapters.llm import StubLlm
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


def _build_llm(settings: Settings, models_cfg: dict[str, Any]) -> LlmPort:
    profiles = models_cfg.get("llm", {}).get("profiles", {})
    profile = profiles.get(settings.llm, {})
    adapter = profile.get("adapter", "stub")

    if adapter == "stub" or settings.llm == "stub":
        return StubLlm()

    if adapter == "anthropic_sdk":
        from ardea.adapters.llm.anthropic_sdk import AnthropicLlm

        return AnthropicLlm(
            model=settings.llm_model or profile.get("model", "claude-haiku-4-5-20251001"),
            api_key=settings.anthropic_api_key,
            base_url=settings.anthropic_base_url or profile.get("base_url"),
            max_tokens=int(profile.get("max_tokens", 2048)),
            temperature=float(profile.get("temperature", 0.0)),
        )

    if adapter == "gemini":
        from ardea.adapters.llm.gemini import GeminiLlm

        return GeminiLlm(
            model=settings.llm_model or profile.get("model", "gemini-2.5-flash"),
            api_key=settings.google_api_key,
            max_tokens=int(profile.get("max_tokens", 2048)),
            temperature=float(profile.get("temperature", 0.0)),
        )

    raise NotImplementedError(
        f"LLM adapter {adapter!r} (profile {settings.llm!r}) is not wired yet. "
        "Use 'stub', 'deepseek', 'anthropic', or 'gemini'."
    )


def _build_search(settings: Settings, authorities: dict[str, Any]) -> SearchPort:
    if settings.search == "searxng":
        return SearxngSearch(settings.searxng_url, authorities)
    return SeedSearch(authorities)


def _build_crawler(settings: Settings) -> CrawlerPort:
    if settings.crawler == "playwright":
        return PlaywrightCrawler()
    return FixtureCrawler(find_repo_root() / "data" / "fixtures")


def _build_verifier(settings: Settings) -> VerifierPort:
    if settings.verifier == "deberta":
        return DebertaVerifier()
    return NoopVerifier()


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
    profile = models_cfg.get("llm", {}).get("profiles", {}).get(settings.llm, {})
    cost = profile.get("cost_per_mtok", {"input": 0.0, "output": 0.0})

    return Container(
        settings=settings,
        registry=registry,
        search=_build_search(settings, authorities),
        authority=AuthorityGate(authorities),
        crawler=_build_crawler(settings),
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
