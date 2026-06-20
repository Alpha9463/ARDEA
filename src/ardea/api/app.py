"""Audit UI backend.

A thin FastAPI surface over the pipeline so the React app can run an economy,
list provisions with their verbatim evidence, and inspect the discovery log /
review + conflict queues. Run with: ``make api`` (uvicorn).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ardea import __version__
from ardea.config import get_settings, load_indicator_registry
from ardea.container import build_container
from ardea.domain.countries import UnknownCountryError, normalize_country
from ardea.domain.models import Pillar, PipelineResult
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


def _resolve(req: RunRequest) -> str:
    """Validate the request and return the canonical economy code (or 422)."""
    from fastapi import HTTPException

    try:
        code = normalize_country(req.country)
    except UnknownCountryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if req.pillar not in (6, 7):
        raise HTTPException(status_code=422, detail="pillar must be 6 or 7")
    return code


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
        "documents": [
            {"title": d.title, "source_url": d.source_url, "binding": d.binding.value}
            for d in documents
        ],
    }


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
        from fastapi import HTTPException

        raise HTTPException(status_code=502, detail=f"{type(exc).__name__}: {exc}") from exc
