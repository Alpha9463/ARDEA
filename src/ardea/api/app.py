"""Audit UI backend.

A thin FastAPI surface over the pipeline so the React app can run an economy,
list provisions with their verbatim evidence, and inspect the discovery log /
review + conflict queues. Run with: ``make api`` (uvicorn).
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
from collections.abc import AsyncIterator
from functools import lru_cache

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ardea import __version__
from ardea.config import Settings, find_repo_root, get_settings, load_indicator_registry
from ardea.container import build_container
from ardea.domain.countries import UnknownCountryError, normalize_country
from ardea.domain.models import Document, Pillar, PipelineResult
from ardea.pipeline import MAX_PROVISION_CHARS, run_pipeline, run_pipeline_text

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
    crawler: str | None = None  # override the crawler: "fixture" (offline) or "playwright" (live)
    no_cache: bool = False  # run fresh: bypass BOTH the crawl cache and the LLM-response cache
    # Map this pasted clause directly, skipping discovery (#50); length-bounded so an
    # oversized paste cannot fan out into uncapped per-chunk LLM calls on a live key.
    provision_text: str | None = Field(default=None, max_length=MAX_PROVISION_CHARS)


def _settings_for(req: RunRequest) -> Settings:
    """Per-request settings: apply the UI's engine (llm) and source (crawler)
    overrides on top of the process defaults, so the toggles work without a
    server restart. Live keys (GEMINI_API_KEY, etc.) come from the API env.

    ``no_cache`` forces a fresh run by zeroing both cache TTLs, so the live crawl
    re-fetches and the AI re-maps (no cached responses) for this request only."""
    settings = get_settings()
    overrides: dict[str, object] = {
        k: v for k, v in (("llm", req.llm), ("crawler", req.crawler)) if v
    }
    if req.no_cache:
        overrides["cache_ttl_s"] = 0.0
        overrides["llm_cache_ttl_s"] = 0.0
    return settings.model_copy(update=overrides) if overrides else settings


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/api/indicators")
def indicators(taxonomy: str = "guide") -> list[dict[str, object]]:
    registry = load_indicator_registry(taxonomy)
    return [s.model_dump() for s in registry.all()]


@lru_cache(maxsize=1)
def _gold_available() -> bool:
    """Whether the gold Database (+ eval extra) is present for recall. `load_gold`
    now degrades to an EMPTY set instead of raising when the untracked workbook is
    absent, so availability is 'gold actually has provisions', not merely 'no error'."""
    try:
        from eval.gold import load_gold

        return bool(load_gold("SG").provisions)
    except Exception:
        return False


@app.get("/api/config")
def config() -> dict[str, object]:
    """The backend's adapter wiring, so the UI can show whether a run is served
    from offline fixtures or a live crawl, and whether the recall readout is
    available."""
    from ardea.llm_contract import MAPPING_SYSTEM

    s = get_settings()
    return {
        "version": __version__,
        "crawler": s.crawler,  # fixture | playwright
        "search": s.search,  # seed | searxng
        "llm_default": s.llm,  # stub | gemini | ...
        "taxonomy": s.taxonomy,
        "gold_available": _gold_available(),
        "mapping_system": MAPPING_SYSTEM,  # the system prompt every mapping call uses
    }


@app.get("/api/gold")
def gold(country: str, pillar: int = 6) -> dict[str, object]:
    """Round 1 gold indicator codes for an economy x pillar, so the UI can show
    recall (covered vs gold) against the result. ``available`` is false when the
    Round 1 Database / eval extra is absent (e.g. a deployed instance)."""
    code = _resolve(RunRequest(country=country, pillar=pillar))
    try:
        from eval.gold import load_gold
        from eval.run import _genuine_absence_codes

        gold_set = load_gold(code)
        codes = sorted(gold_set.codes_for_pillar(pillar))
        # Gold codes whose substantive finding is a genuine absence (polarity-aware).
        # A synthesized absence row covering one of these IS correct coverage —
        # exposed so the UI recall KPI matches eval/run.py exactly instead of
        # under-reporting (e.g. SG P6 showing 3/4 where `make eval` measures 4/4).
        absence = sorted(_genuine_absence_codes(gold_set, load_indicator_registry("guide"), pillar))
        # `available` tracks whether gold DATA is present, not merely that the load
        # didn't raise: the loader now returns an empty set when the untracked
        # workbook is absent, so an empty result means "unavailable", not "0 recall".
        return {"available": bool(codes), "codes": codes, "absence_codes": absence}
    except Exception as exc:
        return {"available": False, "codes": [], "absence_codes": [], "reason": type(exc).__name__}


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
        "served_via": d.served_via,  # fixture | http | browser | bundled_fallback
        "text": d.text,
    }


@app.post("/api/discover")
def discover_only(req: RunRequest) -> dict[str, object]:
    """Fast phase: discover + extract only (no LLM), so the UI can show sources
    and documents immediately while the slow mapping runs separately."""
    from ardea.pipeline.discovery import DiscoveryAgent

    code = _resolve(req)
    container = build_container(_settings_for(req), taxonomy=req.taxonomy)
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
    # RawContent.data defaults to b"" (never None) — HTML fixtures carry their
    # payload in .text, so fall back on truthiness, not `is not None`; the old
    # check served a 200 with an EMPTY body for every HTML document (blank
    # audit iframe), while PDFs worked only because they populate .data.
    data = raw.data or (raw.text or "").encode("utf-8")
    return Response(content=data, media_type=raw.content_type)


@app.get("/api/run/stream")
async def run_stream(
    country: str,
    pillar: int = 6,
    taxonomy: str | None = None,
    llm: str | None = None,
    crawler: str | None = None,
    no_cache: bool = False,
) -> StreamingResponse:
    """Server-Sent Events: stream a full pipeline run so the UI shows the crawl as
    it happens. Each gated source, extracted document and verified mapping is
    pushed the moment discovery/mapping produces it; a final ``result`` event
    carries the complete PipelineResult, then a ``done`` event closes the stream.
    """
    req = RunRequest(
        country=country,
        pillar=pillar,
        taxonomy=taxonomy,
        llm=llm,
        crawler=crawler,
        no_cache=no_cache,
    )
    code = _resolve(req)
    events: queue.Queue[object] = queue.Queue()
    done = object()

    class _StreamTrace:
        def event(self, name: str, **fields: object) -> None:
            events.put({"type": name, **fields})

    def worker() -> None:
        try:
            container = build_container(_settings_for(req), taxonomy=taxonomy)
            container.trace = _StreamTrace()
            result = run_pipeline(container, code, Pillar(pillar))
            events.put({"type": "result", "result": json.loads(result.model_dump_json())})
        except Exception as exc:  # surface live-adapter / crawl errors to the UI
            events.put({"type": "error", "detail": f"{type(exc).__name__}: {exc}"})
        finally:
            events.put(done)

    threading.Thread(target=worker, daemon=True).start()

    async def gen() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        while True:
            event = await loop.run_in_executor(None, events.get)
            if event is done:
                yield "event: done\ndata: {}\n\n"
                break
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/run")
def run(req: RunRequest) -> PipelineResult:
    code = _resolve(req)
    text = (req.provision_text or "").strip()
    try:
        container = build_container(_settings_for(req), taxonomy=req.taxonomy)
        # Raw-provision mode: map a pasted clause directly, skipping discovery (#50).
        if text:
            return run_pipeline_text(container, code, Pillar(req.pillar), text)
        return run_pipeline(container, code, Pillar(req.pillar))
    except Exception as exc:  # surface live-adapter errors (bad key/model/etc.) to the UI
        raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc
