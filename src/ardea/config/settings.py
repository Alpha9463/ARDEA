"""Runtime settings — environment-driven adapter selection.

Defaults are **offline-safe** (stub LLM, hash embeddings, fixture crawler, seed
search, in-memory store) so ``python run.py`` and the test suite run with zero
external services or API keys. A populated ``.env`` (see ``.env.example``) flips
the profiles to real adapters for the live demo.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- adapter profiles ---
    llm: str = Field(default="stub", validation_alias=AliasChoices("ARDEA_LLM"))
    ocr: str = Field(default="tesseract", validation_alias=AliasChoices("ARDEA_OCR"))
    store: str = Field(default="memory", validation_alias=AliasChoices("ARDEA_STORE"))
    embed: str = Field(default="hash", validation_alias=AliasChoices("ARDEA_EMBED"))
    crawler: str = Field(default="fixture", validation_alias=AliasChoices("ARDEA_CRAWLER"))
    search: str = Field(default="seed", validation_alias=AliasChoices("ARDEA_SEARCH"))
    verifier: str = Field(default="noop", validation_alias=AliasChoices("ARDEA_VERIFIER"))
    taxonomy: str = Field(default="guide", validation_alias=AliasChoices("ARDEA_TAXONOMY"))
    # Document-level binding classifier: "heuristic" (deterministic, no-LLM,
    # offline-safe DEFAULT) or "llm" (opt-in; falls back to the heuristic on any
    # model error). Refines the domain-level authority verdict so a policy/guidance
    # document on a government law domain is kept as context but never cited as
    # primary law. LLM-off by default keeps the whole offline suite hermetic.
    binding: str = Field(default="heuristic", validation_alias=AliasChoices("ARDEA_BINDING"))

    # --- discovery agent bounds (keep the live crawl finite + cheap) ---
    discovery_max_pages: int = Field(
        default=40, validation_alias=AliasChoices("ARDEA_DISCOVERY_MAX_PAGES")
    )
    discovery_max_depth: int = Field(
        default=3, validation_alias=AliasChoices("ARDEA_DISCOVERY_MAX_DEPTH")
    )
    discovery_max_documents: int = Field(
        default=15, validation_alias=AliasChoices("ARDEA_DISCOVERY_MAX_DOCUMENTS")
    )
    # Per-host politeness floor between live fetches (seconds). Lower = faster live
    # crawl, less polite; a site's robots.txt Crawl-delay can still raise it.
    crawl_delay_s: float = Field(default=1.0, validation_alias=AliasChoices("ARDEA_CRAWL_DELAY_S"))
    # On-disk crawl cache TTL (seconds) for the live crawler: a re-fetch within the
    # window is served instantly from disk. 0 disables caching. Default 1 day.
    cache_ttl_s: float = Field(default=86400.0, validation_alias=AliasChoices("ARDEA_CACHE_TTL_S"))
    # On-disk LLM-response cache TTL (seconds) for live LLMs: a re-run of the same
    # economy is instant and spends no tokens/quota. 0 disables. Default 7 days.
    llm_cache_ttl_s: float = Field(
        default=604800.0, validation_alias=AliasChoices("ARDEA_LLM_CACHE_TTL_S")
    )

    # --- LLM (Anthropic SDK; DeepSeek-compatible) ---
    llm_model: str | None = Field(default=None, validation_alias=AliasChoices("ARDEA_LLM_MODEL"))
    # Open-weights fallback profile (e.g. "ollama"): when set, the primary LLM is
    # wrapped so a provider error (rate limit, outage) transparently re-routes to a
    # self-hosted model — no single cloud dependency. Empty = no fallback.
    llm_fallback: str | None = Field(
        default=None, validation_alias=AliasChoices("ARDEA_LLM_FALLBACK")
    )
    # Bearer token for an OpenAI-compatible endpoint (vLLM/OpenAI). Ollama needs none.
    openai_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("OPENAI_API_KEY")
    )
    anthropic_base_url: str | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_BASE_URL")
    )
    anthropic_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_API_KEY")
    )
    google_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY")
    )

    # --- services ---
    searxng_url: str = Field(
        default="http://localhost:8888", validation_alias=AliasChoices("SEARXNG_URL")
    )
    postgres_dsn: str = Field(
        default="postgresql://ardea:ardea@localhost:5432/ardea",
        validation_alias=AliasChoices("POSTGRES_DSN"),
    )
    neo4j_uri: str = Field(
        default="bolt://localhost:7687", validation_alias=AliasChoices("NEO4J_URI")
    )
    neo4j_user: str = Field(default="neo4j", validation_alias=AliasChoices("NEO4J_USER"))
    neo4j_password: str = Field(default="", validation_alias=AliasChoices("NEO4J_PASSWORD"))
    # Discovery-graph projection backend: "memory" (offline default) or "neo4j"
    # (uses the neo4j_* connection above). See ADR 0003 + adapters/graph.
    graph: str = Field(default="memory", validation_alias=AliasChoices("ARDEA_GRAPH"))

    # --- paths (overridable for tests / containers) ---
    config_dir: Path | None = Field(default=None, validation_alias=AliasChoices("ARDEA_CONFIG_DIR"))
    data_dir: Path | None = Field(default=None, validation_alias=AliasChoices("ARDEA_DATA_DIR"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
