"""Audit UI backend.

A thin FastAPI surface over the pipeline so the React app can run an economy,
list provisions with their verbatim evidence, and inspect the discovery log /
review + conflict queues. Run with: ``make api`` (uvicorn).
"""

from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ardea import __version__
from ardea.config import find_repo_root, get_settings, load_indicator_registry
from ardea.container import build_container
from ardea.domain.countries import UnknownCountryError, normalize_country
from ardea.domain.models import Document, Pillar, PipelineResult
from ardea.pipeline import run_pipeline

app = FastAPI(title="ARDEA Audit API", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    country: str
    pillar: int = 6
    taxonomy: str | None = None
    llm: str | None = None  # override the LLM profile, e.g. "stub" (offline) or "deepseek" (live)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/api/indicators")
def indicators(taxonomy: str = "guide") -> list[dict[str, object]]:
    registry = load_indicator_registry(taxonomy)
    return [s.model_dump() for s in registry.all()]


@lru_cache(maxsize=1)
def _gold_available() -> bool:
    """Whether the Round 1 gold Database (+ eval extra) is present for recall."""
    try:
        from eval.gold import load_gold

        load_gold("SG")
        return True
    except Exception:
        return False


@app.get("/api/config")
def config() -> dict[str, object]:
    """The backend's adapter wiring, so the UI can show whether a run is served
    from offline fixtures or a live crawl, and whether the recall readout is
    available."""
    s = get_settings()
    return {
        "version": __version__,
        "crawler": s.crawler,  # fixture | playwright
        "search": s.search,  # seed | searxng
        "llm_default": s.llm,  # stub | gemini | ...
        "taxonomy": s.taxonomy,
        "gold_available": _gold_available(),
    }


@app.get("/api/gold")
def gold(country: str, pillar: int = 6) -> dict[str, object]:
    """Round 1 gold indicator codes for an economy x pillar, so the UI can show
    recall (covered vs gold) against the result. ``available`` is false when the
    Round 1 Database / eval extra is absent (e.g. a deployed instance)."""
    code = _resolve(RunRequest(country=country, pillar=pillar))
    try:
        from eval.gold import load_gold

        return {"available": True, "codes": sorted(load_gold(code).codes_for_pillar(pillar))}
    except Exception as exc:
        return {"available": False, "codes": [], "reason": type(exc).__name__}


def _resolve(req: RunRequest) -> str:
    """Validate the request and return the canonical economy code (or 422)."""
    try:
        code = normalize_country(req.country)
    except UnknownCountryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if req.pillar not in (6, 7):
        raise HTTPException(status_code=422, detail="pillar must be 6 or 7")
    return code


def _doc_payload(d: Document) -> dict[str, object]:
    """Serialise an extracted document for the UI, including the OCR metadata the
    OCR demo needs (doc_type, CER, page_count) and the extracted text itself, so
    a scanned source can show its recovered text next to the page image."""
    return {
        "title": d.title,
        "source_url": d.source_url,
        "binding": d.binding.value,
        "doc_type": d.doc_type.value,  # html | pdf_native | pdf_scanned
        "ocr_cer": d.ocr_cer,  # None unless the source was OCR'd
        "page_count": d.page_count,
        "text": d.text,
    }


@app.post("/api/discover")
def discover_only(req: RunRequest) -> dict[str, object]:
    """Fast phase: discover + extract only (no LLM), so the UI can show sources
    and documents immediately while the slow mapping runs separately."""
    from ardea.pipeline.discovery import DiscoveryAgent

    code = _resolve(req)
    container = build_container(get_settings(), taxonomy=req.taxonomy)
    discovered = DiscoveryAgent(container).run(code, Pillar(req.pillar))
    sources, documents = discovered.sources, discovered.documents
    return {
        "sources": [s.model_dump(mode="json") for s in sources],
        "documents": [_doc_payload(d) for d in documents],
    }


@app.get("/api/source")
def source(url: str) -> Response:
    """Serve a discovered document's raw bytes from the offline fixture set so the
    browser can render it (the scanned PDF in the OCR view, audited PDFs, etc.).

    Manifest-gated: only URLs ARDEA actually shipped a fixture for are served, so
    this is never an open proxy — it cannot fetch an arbitrary URL or file path.
    """
    from ardea.adapters.crawler import FixtureCrawler

    crawler = FixtureCrawler(find_repo_root() / "data" / "fixtures")
    try:
        raw = crawler.fetch(url)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    data = raw.data if raw.data is not None else (raw.text or "").encode("utf-8")
    return Response(content=data, media_type=raw.content_type)


@app.post("/api/run")
def run(req: RunRequest) -> PipelineResult:
    code = _resolve(req)
    settings = get_settings()
    if req.llm:
        # Live keys (GEMINI_API_KEY / ANTHROPIC_API_KEY) come from the API process env.
        settings = settings.model_copy(update={"llm": req.llm})
    try:
        container = build_container(settings, taxonomy=req.taxonomy)
        return run_pipeline(container, code, Pillar(req.pillar))
    except Exception as exc:  # surface live-adapter errors (bad key/model/etc.) to the UI
        raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc
