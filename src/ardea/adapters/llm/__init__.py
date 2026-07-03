"""LLM adapters.

* ``StubLlm`` — deterministic, offline. Parses the same prompt the real adapters
  receive and emits keyword-grounded mappings whose excerpts are real substrings
  of the chunk, so verbatim verification genuinely passes. Used by tests + the
  offline slice.
* ``AnthropicLlm`` (``anthropic_sdk`` module) — the production adapter; one code
  path for Claude and DeepSeek via a ``base_url`` override.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

from pydantic import BaseModel

from ardea.llm_contract import CAND_CLOSE, CAND_OPEN, CHUNK_CLOSE, CHUNK_OPEN
from ardea.ports import LlmPort, LlmUsage

_SENT_SPLIT = re.compile(r"(?<=[.;])\s+|\n+")


class LlmUnreachableError(RuntimeError):
    """A self-hosted / remote LLM endpoint could not be reached (connection refused
    or timed out). Deliberately NOT a programming error, so a configured fallback
    still engages (``default_should_fallback``); when there is no fallback the CLI
    turns it into one actionable line instead of a raw transport traceback."""

    def __init__(self, base_url: str, model: str):
        self.base_url = base_url
        self.model = model
        super().__init__(
            f"Cannot reach the self-hosted LLM at {base_url} (model {model!r}). "
            "Start it — e.g. `ollama serve` then `ollama pull "
            f"{model}` — or unset ARDEA_LLM to use the offline stub."
        )


def _between(text: str, open_tag: str, close_tag: str) -> str:
    start = text.find(open_tag)
    end = text.find(close_tag)
    if start == -1 or end == -1:
        return ""
    return text[start + len(open_tag) : end].strip()


def _excerpt_around(chunk: str, keyword: str) -> str | None:
    """Return a real-substring excerpt of ``chunk`` containing ``keyword``.

    The keyword is matched whitespace-flexibly (each space -> ``\\s+``) so an OCR'd
    scan that wraps a provision mid-keyword still resolves; the returned excerpt is
    sliced straight from ``chunk``, so it stays a verbatim substring of the source.
    Word-boundary anchored so a keyword never matches INSIDE a larger word — e.g.
    "lawful access" must not fire on "un\ *lawful access*" (a data-security clause
    would otherwise false-map to 7.5 government-access), nor "ban" on "urban".
    """
    pattern = r"\b" + r"\s+".join(re.escape(tok) for tok in keyword.split()) + r"\b"
    m = re.search(pattern, chunk, re.I)
    if m is None:
        return None
    idx, end = m.start(), m.end()
    # Expand to the enclosing sentence; widen to a window if too short.
    left = max(chunk.rfind(".", 0, idx), chunk.rfind("\n", 0, idx)) + 1
    right_dot = chunk.find(".", end)
    right = right_dot + 1 if right_dot != -1 else min(len(chunk), end + 160)
    excerpt = chunk[left:right].strip()
    if len(excerpt) < 24:
        right = min(len(chunk), end + 140)
        excerpt = chunk[max(0, idx - 20) : right].strip()
    return excerpt or None


_PERSONAL_RE = re.compile(r"\bpersonal data\b|\bdata subject\b|\bpersonal information\b", re.I)
_HORIZONTAL_RE = re.compile(
    r"\bany organisation\b|\bany organization\b|\bany person\b|\bacross sectors\b|\bhorizontal\b",
    re.I,
)
# Named-sector triggers (coverage=sectoral). A measure that binds a single named
# sector scores LOWER than a horizontal one and must NOT be miscast as horizontal
# (issue #47, e.g. a financial-sector cyber-hygiene notice is sectoral, not a
# horizontal cybersecurity framework). Horizontal language always wins over these
# — a general law that merely mentions banks is still horizontal.
_SECTOR_RES: list[tuple[str, re.Pattern[str]]] = [
    (
        "financial",
        re.compile(
            r"\bbank(s|ing)?\b|\bfinancial institution|\binsurer|\binsurance\b|"
            r"\bsecurities\b|\bcapital market",
            re.I,
        ),
    ),
    ("telecom", re.compile(r"\btelecommunication|\btelco\b|\bnetwork service provider", re.I)),
    ("health", re.compile(r"\bhealthcare\b|\bhospital|\bmedical\b|\bpatient", re.I)),
    ("energy", re.compile(r"\belectricity\b|\bpower grid\b|\benergy sector", re.I)),
]


def _detect_sector(chunk: str) -> str:
    """Return the first named sector the chunk binds, or '' if none/horizontal."""
    for sector, pattern in _SECTOR_RES:
        if pattern.search(chunk):
            return sector
    return ""


def _classify_scope(chunk: str) -> tuple[str, str, str]:
    """Deterministic (coverage, data_type, sector) signal from a chunk, for the stub.

    Coverage precedence: explicit horizontal language wins; otherwise a named
    sector marks the measure sectoral (carrying that sector); else unknown."""
    data_type = "personal" if _PERSONAL_RE.search(chunk) else "unknown"
    if _HORIZONTAL_RE.search(chunk):
        return "horizontal", data_type, ""
    sector = _detect_sector(chunk)
    if sector:
        return "sectoral", data_type, sector
    return "unknown", data_type, ""


class StubLlm:
    """Deterministic LlmPort double for offline runs and tests."""

    model_name = "stub-deterministic-v1"

    @property
    def model_id(self) -> str:
        return self.model_name

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        chunk = _between(prompt, CHUNK_OPEN, CHUNK_CLOSE)
        cand_raw = _between(prompt, CAND_OPEN, CAND_CLOSE)
        candidates = json.loads(cand_raw) if cand_raw else []

        provisions: list[dict[str, object]] = []
        for cand in candidates:
            code = cast(str, cand.get("code", ""))
            keywords = cast(list[str], cand.get("keywords", []))
            for kw in keywords:
                excerpt = _excerpt_around(chunk, kw)
                if excerpt is None:
                    continue
                cov, dtype, sec = _classify_scope(chunk)
                provisions.append(
                    {
                        "indicator_code": code,
                        "verbatim_excerpt": excerpt,
                        "mapping_rationale": (
                            f"This provision addresses '{kw}', matching {code} "
                            f"({cand.get('name', '')})."
                        )[:300],
                        "conflict_detected": False,
                        "reasoning_trace": f"Matched candidate keyword '{kw}'.",
                        "confidence": round(min(0.95, 0.6 + 0.02 * len(kw.split())), 2),
                        # Deterministic RDTII scoping signals so the offline path
                        # exercises coverage/data_type/relevance like a live mapper.
                        "coverage": cov,
                        "sector": sec,
                        "data_type": dtype,
                        "relevance": round(min(0.95, 0.6 + 0.02 * len(kw.split())), 2),
                    }
                )
                break  # at most one provision per candidate per chunk
        usage = LlmUsage(
            input_tokens=len(prompt) // 4, output_tokens=40 * len(provisions), model=self.model_name
        )
        return {"provisions": provisions}, usage


class FallbackLlm:
    """Try a primary LLM; on failure, fall back to a second one.

    The rubric asks for a switchable open-source fallback when a commercial API is
    used, and live AI-mode otherwise hangs/crashes when the cloud quota is exhausted
    (the single point of failure). Wrapping the commercial primary with a self-hosted
    open-weights fallback (e.g. Gemini -> Ollama) removes that dependency: a primary
    error (rate limit, network, outage) transparently re-routes to the fallback. The
    returned ``LlmUsage.model`` reports which model actually served the call, so cost
    and provenance stay honest.
    """

    def __init__(
        self,
        primary: LlmPort,
        fallback: LlmPort,
        *,
        should_fallback: Callable[[Exception], bool] | None = None,
    ):
        self._primary = primary
        self._fallback = fallback
        # Default: fall back on ANY primary error (resilience-first). A caller can
        # narrow this (e.g. only on rate-limit/timeout) via the predicate.
        self._should_fallback = should_fallback or (lambda _exc: True)

    @property
    def model_id(self) -> str:
        # Stable identity = the primary, so the on-disk cache key doesn't change
        # depending on which backend happened to serve a given call.
        return self._primary.model_id

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        try:
            return self._primary.structured_generate(system=system, prompt=prompt, schema=schema)
        except Exception as exc:
            if not self._should_fallback(exc):
                raise
            return self._fallback.structured_generate(system=system, prompt=prompt, schema=schema)

    def close(self) -> None:
        """Release both backends' resources (duck-typed, like ``crawler.close``)."""
        getattr(self._primary, "close", lambda: None)()
        getattr(self._fallback, "close", lambda: None)()


# Clear programming errors that must SURFACE instead of silently re-routing to the
# fallback (#56): a TypeError/AttributeError/NameError in the primary call path is a
# code bug (e.g. a schema misuse), and masking it behind the fallback makes it
# undiagnosable. Deliberately NOT included: KeyError/IndexError/JSONDecodeError/
# ValueError — those arise from a MALFORMED PROVIDER PAYLOAD, which is exactly the
# provider misbehaviour the fallback exists for. This contract requires adapters to
# NORMALISE payload-shape failures to ValueError rather than let a null field leak a
# raw TypeError/AttributeError (see OpenAiCompatibleLlm.structured_generate).
# Everything else stays resilience-first (fall back).
_PROGRAMMING_ERRORS = (TypeError, AttributeError, NameError)


def default_should_fallback(exc: Exception) -> bool:
    """Container-default fallback predicate: re-route on provider/transport errors,
    re-raise obvious programming errors."""
    return not isinstance(exc, _PROGRAMMING_ERRORS)


class CachingLlm:
    """Decorator: cache structured LLM responses on disk, keyed by model+system+prompt.

    Mapping calls the model once per chunk; a free-tier key (e.g. Gemini's
    20 req/min) makes a first run slow as it rate-limits. This wrapper persists each
    response so a RE-RUN of the same economy is instant and spends ZERO tokens/quota
    — the mapping of a fixed statute is deterministic, so the cache is safe. A cache
    hit reports zero usage so the cost/quota readout stays honest. Pure disk I/O.
    """

    def __init__(
        self,
        inner: LlmPort,
        cache_dir: Path,
        ttl_s: float = 604800.0,  # 7 days — statute mappings are stable
        *,
        clock: Callable[[], float] = time.time,
    ):
        self._inner = inner
        self._dir = Path(cache_dir)
        self._ttl = ttl_s
        self._clock = clock

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def _path(self, system: str, prompt: str, schema: type[BaseModel]) -> Path:
        # Include the response schema: the same prompt under a different schema is a
        # different request, so it must not reuse a cached response.
        schema_repr = json.dumps(schema.model_json_schema(), sort_keys=True)
        digest = hashlib.sha256(
            f"{self._inner.model_id}\x00{system}\x00{prompt}\x00{schema_repr}".encode()
        ).hexdigest()
        return self._dir / f"{digest[:32]}.json"

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        path = self._path(system, prompt, schema)
        if path.is_file():
            try:
                blob = json.loads(path.read_text(encoding="utf-8"))
                fresh = isinstance(blob, dict) and (
                    self._ttl <= 0 or self._clock() - float(blob.get("cached_at", 0)) <= self._ttl
                )
                if fresh:
                    # Cache hit: no model call, so no tokens/quota are consumed.
                    return cast("dict[str, object]", blob["payload"]), LlmUsage(model=self.model_id)
            except (OSError, json.JSONDecodeError, KeyError, ValueError, TypeError, AttributeError):
                pass
        payload, usage = self._inner.structured_generate(
            system=system, prompt=prompt, schema=schema
        )
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"payload": payload, "cached_at": self._clock()}), encoding="utf-8"
            )
            tmp.replace(path)  # atomic
        except OSError:
            pass  # a cache write failure must never break a run
        return payload, usage

    def close(self) -> None:
        """Pass close through to the wrapped adapter (duck-typed)."""
        getattr(self._inner, "close", lambda: None)()
