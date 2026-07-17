"""Ports — the hexagon boundary.

Each port is a structural :class:`typing.Protocol`: adapters satisfy it by shape,
not by inheritance, so the pipeline depends only on these contracts and any
implementation can be swapped via configuration. Boundary transport types
(``RawContent``, ``LlmUsage``) live here because they cross the domain edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from ardea.domain.graph import DiscoveryGraph, EdgeKind, GraphEdge, GraphNode
from ardea.domain.models import (
    AuthorityStatus,
    Binding,
    Chunk,
    DiscoveredSource,
    Document,
    Pillar,
)


@dataclass(frozen=True)
class RawContent:
    """Raw bytes/text fetched from a URL, before type-routing/extraction."""

    url: str
    content_type: str
    data: bytes = b""
    text: str | None = None  # set when the fetcher already has decoded text
    source_path: str | None = None  # local file the bytes came from (fixtures / saved PDFs)
    # How the bytes were obtained, for demo transparency: "fixture" (offline),
    # "http" (server GET), "browser" (headless Chromium), "bundled_fallback"
    # (live fetch failed -> served the bundled scanned copy), "cache" (served from
    # the on-disk crawl cache). None = unset.
    served_via: str | None = None
    # Live-crawl "good citizen" signals (None offline / on a cache hit):
    robots_allowed: bool | None = None  # robots.txt permitted this fetch
    crawl_delay_s: float | None = None  # per-host politeness floor applied
    throttle_wait_s: float | None = None  # how long we actually waited to be polite


@dataclass
class LlmUsage:
    """Token accounting for one or more LLM calls."""

    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""

    def __add__(self, other: LlmUsage) -> LlmUsage:
        return LlmUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            model=self.model or other.model,
        )


@dataclass
class AuthorityVerdict:
    status: AuthorityStatus
    binding: Binding
    kind: str = "unknown"
    reason: str = ""


@dataclass(frozen=True)
class BindingJudgement:
    """A DOCUMENT-level verdict on whether a fetched document is primary law.

    The authority gate judges the HOST (domain-level); this judges the DOCUMENT
    itself. ``binding`` is BINDING for primary legislation we may cite, GUIDANCE
    for a non-binding genre (strategy / guideline / policy / code of practice /
    circular / advisory / report / consultation), or UNKNOWN when neither signal
    is present. ``reason`` is a short machine tag for the trace (e.g.
    ``primary_law_url``, ``strong_marker:strategy``)."""

    binding: Binding
    reason: str = ""
    confidence: float = 0.0


@runtime_checkable
class SearchPort(Protocol):
    """Discovers candidate source URLs / seeds for a country."""

    def seeds(self, country: str) -> list[DiscoveredSource]: ...

    def search(self, query: str, country: str, limit: int = 10) -> list[str]: ...


@runtime_checkable
class AuthorityPort(Protocol):
    """Judges whether a URL is an authoritative government source."""

    def judge(self, url: str, country: str) -> AuthorityVerdict: ...


@runtime_checkable
class BindingClassifierPort(Protocol):
    """Refines the authority gate's DOMAIN-level binding tag to the DOCUMENT level.

    The gate says "this host is a government law portal"; this says "this specific
    fetched document is / is not primary legislation". Fed the extracted title,
    URL and full text. Adapters: a deterministic heuristic (offline default) and
    an opt-in LLM classifier. Selected by ``ARDEA_BINDING``."""

    def classify(self, *, title: str, url: str, text: str) -> BindingJudgement: ...


@runtime_checkable
class CrawlerPort(Protocol):
    """Fetches a URL (static or JS-rendered), respecting robots.txt."""

    def fetch(self, url: str) -> RawContent: ...


@runtime_checkable
class ExtractorPort(Protocol):
    """Routes raw content by type and returns a normalised Document."""

    def extract(self, raw: RawContent, country: str) -> Document: ...

    def chunk(self, document: Document) -> list[Chunk]: ...


@runtime_checkable
class OcrPort(Protocol):
    """Optical character recognition for scanned PDFs. Returns (text, CER)."""

    def ocr(self, data: bytes) -> tuple[str, float]: ...


@runtime_checkable
class EmbeddingPort(Protocol):
    """Embeds texts for the Pass-1 semantic filter."""

    def embed(self, texts: list[str]) -> list[list[float]]: ...

    @property
    def dim(self) -> int: ...


@runtime_checkable
class LlmPort(Protocol):
    """Schema-constrained generation. Returns parsed dict + token usage."""

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]: ...

    @property
    def model_id(self) -> str: ...


@runtime_checkable
class VerifierPort(Protocol):
    """Independent second-opinion classifier (e.g. DeBERTa NLI).

    Returns True/False if it has an opinion on whether ``text`` supports
    ``indicator_definition``, or None to abstain.
    """

    def agrees(self, text: str, indicator_code: str, indicator_definition: str) -> bool | None: ...


@runtime_checkable
class StorePort(Protocol):
    """Persists evidence and serves it back for export / the Audit UI."""

    def save_document(self, document: Document) -> None: ...

    def save_chunks(self, chunks: list[Chunk]) -> None: ...

    def get_document(self, document_id: str) -> Document | None: ...


@runtime_checkable
class TracePort(Protocol):
    """Observability sink (e.g. Langfuse). A no-op adapter satisfies this."""

    def event(self, name: str, **fields: object) -> None: ...


@runtime_checkable
class GraphPort(Protocol):
    """Discovery-graph projection (ADR 0003). An in-memory adapter satisfies this,
    so the pipeline runs and ships output even when no Neo4j is present."""

    def project(self, graph: DiscoveryGraph) -> None: ...

    def neighbors(self, key: str, kind: EdgeKind | None = None) -> list[GraphEdge]: ...

    def chase(self, key: str, *, max_hops: int = 2) -> list[GraphNode]: ...

    def close(self) -> None: ...


__all__ = [
    "AuthorityPort",
    "AuthorityVerdict",
    "Binding",
    "BindingClassifierPort",
    "BindingJudgement",
    "Chunk",
    "CrawlerPort",
    "DiscoveredSource",
    "DiscoveryGraph",
    "Document",
    "EdgeKind",
    "EmbeddingPort",
    "ExtractorPort",
    "GraphEdge",
    "GraphNode",
    "GraphPort",
    "LlmPort",
    "LlmUsage",
    "OcrPort",
    "Pillar",
    "RawContent",
    "SearchPort",
    "StorePort",
    "TracePort",
    "VerifierPort",
]
