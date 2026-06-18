# 0001 — Python for the backend/pipeline

**Status:** Accepted · 2026-06-13

## Context
ARDEA needs agent orchestration, web crawling, PDF parsing, OCR, embeddings,
constrained LLM decoding, an NLI classifier, and a web API. The hackathon scores
a *modular backend* and *cost-efficiency*, not raw throughput.

## Decision
Implement the backend/pipeline in **Python 3.11+**; the audit UI in
TypeScript/React.

## Rationale
Every required capability is Python-native and best-in-class there: LangGraph,
Playwright, Trafilatura, PyMuPDF, PaddleOCR/Tesseract, Transformers/DeBERTa,
Outlines, vLLM/Ollama, FastAPI. A second language (Go/Rust) would fragment the
stack and forfeit the ML/OCR ecosystem with no compensating benefit at this
scale.

## Consequences
- One language for the whole pipeline; trivial to onboard reviewers.
- CPU-bound hotspots (string-match verify) are cheap; if any becomes a
  bottleneck it is isolated behind a port and can be rewritten without touching
  callers.
