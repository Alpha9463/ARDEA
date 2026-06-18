"""LLM mapping contract — prompt + schema shared by adapters and the mapper.

Kept at the top level (depending only on stdlib + pydantic) so both an adapter
(``ardea.adapters.llm``) and a pipeline node (``ardea.pipeline.nodes``) can import
it without creating an import cycle through the composition root.

The system prompt is ARDEA's anti-hallucination charter — what the model MAY and
MAY NOT do. The structured schema (``LlmMappingResponse``) is enforced by the
adapter (tool-use for Anthropic/DeepSeek, Outlines for OSS), and the quoted
excerpt is independently re-verified against the source afterwards, so these
instructions are a backstop, not the guarantee.

The markers let the deterministic ``StubLlm`` parse the same prompt the real
adapters receive, keeping the offline path faithful to production.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

CHUNK_OPEN = "<<<CHUNK>>>"
CHUNK_CLOSE = "<<<END_CHUNK>>>"
CAND_OPEN = "<<<CANDIDATES_JSON>>>"
CAND_CLOSE = "<<<END_CANDIDATES>>>"

MAPPING_SYSTEM = (
    "You are a legal-evidence extraction engine for the ESCAP RDTII framework. "
    "You map provisions of a single legal document to RDTII indicators.\n\n"
    "YOU MAY: identify clauses that match a candidate indicator; copy the EXACT "
    "source text of the matching clause into `verbatim_excerpt`; give a short "
    "`mapping_rationale` naming the legal mechanism; flag `conflict_detected` "
    "when one article contains both a prohibition and an exception; give a "
    "calibrated `confidence`.\n\n"
    "YOU MAY NOT: invent or paraphrase citations; quote text that is not present "
    "verbatim in the provided chunk; map a clause that does not clearly match any "
    "candidate; decide which source is authoritative; output anything outside the "
    "required schema. If nothing in the chunk matches, return an empty list."
)


class LlmProvision(BaseModel):
    """One indicator mapping as emitted by the model (offsets added post-hoc)."""

    indicator_code: str
    verbatim_excerpt: str
    mapping_rationale: str = Field(default="", max_length=300)
    conflict_detected: bool = False
    reasoning_trace: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class LlmMappingResponse(BaseModel):
    provisions: list[LlmProvision] = Field(default_factory=list)


def build_mapping_prompt(chunk_text: str, candidates: list[dict[str, object]]) -> str:
    """Render the user prompt for one chunk against its candidate indicators."""
    return (
        "Map any matching provisions in the CHUNK below to the CANDIDATE "
        "indicators. Return JSON matching the schema; quote source text exactly.\n\n"
        f"{CHUNK_OPEN}\n{chunk_text}\n{CHUNK_CLOSE}\n\n"
        f"{CAND_OPEN}\n{json.dumps(candidates, ensure_ascii=False)}\n{CAND_CLOSE}\n"
    )
