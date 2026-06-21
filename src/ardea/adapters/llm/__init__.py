"""LLM adapters.

* ``StubLlm`` — deterministic, offline. Parses the same prompt the real adapters
  receive and emits keyword-grounded mappings whose excerpts are real substrings
  of the chunk, so verbatim verification genuinely passes. Used by tests + the
  offline slice.
* ``AnthropicLlm`` (``anthropic_sdk`` module) — the production adapter; one code
  path for Claude and DeepSeek via a ``base_url`` override.
"""

from __future__ import annotations

import json
import re
from typing import cast

from pydantic import BaseModel

from ardea.llm_contract import CAND_CLOSE, CAND_OPEN, CHUNK_CLOSE, CHUNK_OPEN
from ardea.ports import LlmUsage

_SENT_SPLIT = re.compile(r"(?<=[.;])\s+|\n+")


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
    """
    pattern = r"\s+".join(re.escape(tok) for tok in keyword.split())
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


def _classify_scope(chunk: str) -> tuple[str, str]:
    """Deterministic (coverage, data_type) signal from a chunk, for the stub."""
    coverage = "horizontal" if _HORIZONTAL_RE.search(chunk) else "unknown"
    data_type = "personal" if _PERSONAL_RE.search(chunk) else "unknown"
    return coverage, data_type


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
                cov, dtype = _classify_scope(chunk)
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
                        "sector": "",
                        "data_type": dtype,
                        "relevance": round(min(0.95, 0.6 + 0.02 * len(kw.split())), 2),
                    }
                )
                break  # at most one provision per candidate per chunk
        usage = LlmUsage(
            input_tokens=len(prompt) // 4, output_tokens=40 * len(provisions), model=self.model_name
        )
        return {"provisions": provisions}, usage
