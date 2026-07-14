# ARDEA architecture

ARDEA is a hexagonal pipeline that turns a **country name** into **citation-verified
RDTII Pillar 6/7 mappings**. This document is the map; the [ADRs](adr/) hold the *why*.

## The hexagon

```
                         ┌──────────────────────────── domain core (pure) ───────────────────────────┐
                         │  models · indicators registry · verification · scoring · discovery tags    │
                         └───────────────────────────────────────────────────────────────────────────┘
        ports (Protocols):  Search  Authority  Crawler  Extractor  Ocr  Embedding  Llm  Verifier  Store  Trace
        adapters:           Seed/    gov-TLD    Fixture/ Routing+   Tess/ Hash/     Stub/ Noop/    Memory/ Noop/
                            SearXNG  gate       Playwright chunker  Paddle BGE-M3   Anthropic Deberta Postgres Langfuse
                                                                                   (Claude/DeepSeek)  +Neo4j
```

`container.py` (composition root) is the only module that wires adapters to ports,
driven by `ARDEA_*` env vars. Everything else depends on the **ports**.

## The six layers (pipeline)

| Layer | Module | What it does |
|---|---|---|
| **L1 Discover** | `pipeline/discovery.DiscoveryAgent` | Bounded frontier crawl: seed from the authority registry (+ optional SearXNG queries), gate every URL to authoritative government domains, navigate portals to the actual instruments, and **chase in-text legal cross-references** to amending/subsidiary law → NEW evidence. |
| **L2 Extract** | `adapters/extract` | Route by type → Trafilatura (HTML) / PyMuPDF (native PDF) / OCR (scanned, CER<5%) / python-docx. Chunk at article/section boundaries with real char offsets. |
| **L3 Store** | `adapters/store` | In-memory (shipped — each run's exports are the durable record); Neo4j discovery-graph projection adapter exists but is not wired into the runner; Postgres+pgvector deferred (ADR-0003 amendment). |
| **L4 Map+Verify** | `pipeline/nodes.map_documents` | Pass-1 semantic filter (cosine ≥ 0.45, keyword recall guard) → schema-constrained LLM → **deterministic verbatim verify** → DeBERTa second opinion → route AUTO_ACCEPT / REVIEW / CONFLICT / REJECTED. |
| **L5 Export** | `pipeline/export` | CSV (exact template) + JSON + discovery_log + cost_estimate. |
| **L6 Audit UI** | `api/` + `ui/` | FastAPI + React table of provisions with verbatim evidence; PDF.js side-by-side highlight (roadmap). |

## Data flow (one provision)

```
DiscoveredSource ──fetch──▶ Document ──chunk──▶ Chunk ──filter──▶ candidate indicators
   ──LLM(schema)──▶ LlmProvision{verbatim_excerpt} ──verify──▶ VerifiedMapping{status, source_span}
   ──(not REJECTED)──▶ OutputRow ──▶ CSV/JSON
```

The **anti-hallucination invariant**: an `OutputRow` exists only if its excerpt was
relocated verbatim in the source document (`verification.verify_excerpt`).

## Configuration

| File | Purpose |
|---|---|
| [`configs/indicators.yaml`](../configs/indicators.yaml) | Indicator taxonomy (guide/template profiles), definitions, scoring rubric, weights. |
| [`configs/authorities.yaml`](../configs/authorities.yaml) | Authority allowlist + discovery seeds per country. |
| [`configs/models.yaml`](../configs/models.yaml) | LLM/embedding profiles + cost-per-token. |
| `.env` | Adapter selection + secrets (see `.env.example`). |

## Roadmap

Done: SG×P6 slice; **discovery agent (portal navigation + reference-chasing)**.
Next: real run (live SearXNG + Playwright crawl + DeepSeek/Claude LLM, measured
vs the Round 1 DB) → widen to AU/MY + Pillar 7 → OCR scanned-PDF demo → DeBERTa
verifier + conflict disambiguation → React/PDF.js audit UI → Neo4j discovery-graph
projection → Zone-3 scoring → eval hardening + pitch assets. See the [ADRs](adr/).
