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
import warnings
from typing import cast

from pydantic import BaseModel, Field, field_validator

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
    "FOR EACH MAPPING ALSO CLASSIFY (these drive the RDTII score):\n"
    "- `coverage`: 'horizontal' if the measure applies across all sectors / is "
    "cross-cutting (e.g. a general data-protection Act); 'sectoral' if it is "
    "limited to a named sector (banking, telecom, health, ...); else 'unknown'.\n"
    "- `sector`: the named sector when coverage is 'sectoral' (else empty).\n"
    "- `data_type`: 'personal' if it governs personal data / data subjects; "
    "'non_personal' if it governs non-personal or a specific data set; else "
    "'unknown'.\n"
    "- `relevance`: 0..1 — how squarely the clause falls within the candidate "
    "indicator's RDTII SCOPE (read each candidate's `scope_notes`). This is "
    "DISTINCT from `confidence`: confidence = how sure you are the quote/match is "
    "correct; relevance = how in-scope the clause is for RDTII. Obey each "
    "candidate's `scope_notes` and `precedence_rule`: if `scope_notes` says a "
    "category (e.g. GOVERNMENT data) is NOT scored and the clause is that "
    "category, set `relevance` near 0 (or omit the mapping). When `precedence_rule` "
    "applies (a prohibition plus an exception), map the operative qualified clause "
    "and set `conflict_detected`.\n\n"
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
    # RDTII scoping signals (strings, normalised to enums downstream so a lenient
    # model never trips validation): horizontal|sectoral|unknown, the named
    # sector, personal|non_personal|unknown, and in-scope relevance (0..1).
    coverage: str = "unknown"
    sector: str = ""
    data_type: str = "unknown"
    # None = the model did not emit a relevance (assume in-scope-but-uncertain
    # downstream); an explicit value — including 0.0 for "out of scope" — is honoured.
    relevance: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("mapping_rationale", mode="before")
    @classmethod
    def _cap_rationale(cls, value: object) -> object:
        """Trim an over-long rationale instead of rejecting the whole mapping.

        The 300-char cap is the submission template's, but Gemini's strict
        response_schema REJECTS nested constraints (maxLength) — see the note in
        ``adapters/llm/gemini.py`` — so the model is never told the cap, and a
        301-char rationale raised ValidationError and killed a whole live run
        (seen on SG Pillar 7). The template says this field is "NOT directly
        scored"; a verified citation must never be destroyed by a cosmetic one.
        Trim on a word boundary and keep the mapping.
        """
        if not isinstance(value, str) or len(value) <= 300:
            return value
        return f"{value[:297].rsplit(' ', 1)[0].rstrip(' .,;:')}…"


class LlmMappingResponse(BaseModel):
    provisions: list[LlmProvision] = Field(default_factory=list)


def parse_llm_json(text: str | None, *, model: str) -> dict[str, object]:
    """Parse a model's JSON body, failing SAFE instead of killing the run.

    A model that hits its output-token budget mid-string returns a TRUNCATED
    object ('{"provisions": [{"verbatim_excer'). Unguarded, ``json.loads`` then
    raises and takes down the whole economy x pillar run — which the rubric scores
    as an end-to-end workflow failure, and which on demo day is a crash in front
    of the panel. Dropping one chunk costs recall; crashing costs everything.

    So: warn loudly (never silently), yield no provisions, and let the run finish.
    Nothing is lost in correctness terms — a half-parsed excerpt could never have
    survived the verbatim gate anyway. The warning names the fix, because the real
    remedy is a bigger ``max_tokens`` for that profile, not a quieter parser.
    """
    body = (text or "").strip()
    if not body:
        return {}
    try:
        return cast("dict[str, object]", json.loads(body))
    except json.JSONDecodeError as exc:
        warnings.warn(
            f"{model}: unparseable JSON response ({exc}). Most likely truncated at "
            f"the output-token limit — this chunk yields no mappings. Raise "
            f"max_tokens for this profile in configs/models.yaml.",
            RuntimeWarning,
            stacklevel=2,
        )
        return {}


def build_mapping_prompt(chunk_text: str, candidates: list[dict[str, object]]) -> str:
    """Render the user prompt for one chunk against its candidate indicators.

    Candidates carry `scope_notes`, `scoring` and `precedence_rule` so the model
    can apply the RDTII scoping rules (coverage, government-data carve-outs,
    prohibition-vs-exception precedence) rather than matching on name alone.
    """
    return (
        "Map any matching provisions in the CHUNK below to the CANDIDATE "
        "indicators. Use each candidate's `scope_notes`/`scoring`/`precedence_rule` "
        "to set coverage, data_type, sector and relevance. Return JSON matching the "
        "schema; quote source text exactly.\n\n"
        f"{CHUNK_OPEN}\n{chunk_text}\n{CHUNK_CLOSE}\n\n"
        f"{CAND_OPEN}\n{json.dumps(candidates, ensure_ascii=False)}\n{CAND_CLOSE}\n"
    )
