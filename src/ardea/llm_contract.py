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
    "- `economy_scope`: for a cross-border transfer ban/restriction, 'single' if "
    "it targets ONE named destination economy, 'multiple' if it applies generally "
    "or to several economies; else 'unknown'.\n"
    "- `relevance`: 0..1 — how squarely the clause falls within the candidate "
    "indicator's RDTII SCOPE (read each candidate's `scope_notes`). This is "
    "DISTINCT from `confidence`: confidence = how sure you are the quote/match is "
    "correct; relevance = how in-scope the clause is for RDTII. Obey each "
    "candidate's `scope_notes` and `precedence_rule`: if `scope_notes` says a "
    "category (e.g. GOVERNMENT data) is NOT scored and the clause is that "
    "category, set `relevance` near 0 (or omit the mapping). When `precedence_rule` "
    "applies (a prohibition plus an exception), map the operative qualified clause "
    "and set `conflict_detected`.\n\n"
    "NON-ENGLISH SOURCES: when the chunk is not in English, still quote the "
    "matching clause EXACTLY in its ORIGINAL language/script in `verbatim_excerpt` "
    "(the verbatim check runs against the source text, so any translation there "
    "would be rejected); write `mapping_rationale` in English; and put a one-line "
    "English gloss of the quoted clause in `translation_gloss`. Leave "
    "`translation_gloss` empty for English sources.\n\n"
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
    economy_scope: str = "unknown"  # multiple | single | unknown (6.1 third axis)
    # None = the model did not emit a relevance (assume in-scope-but-uncertain
    # downstream); an explicit value — including 0.0 for "out of scope" — is honoured.
    relevance: float | None = Field(default=None, ge=0.0, le=1.0)
    # One-line English gloss of a NON-English verbatim excerpt (#51). The excerpt
    # itself always stays in the original language/script (the verbatim gate would
    # reject a translation); the gloss travels in the row Notes so a reviewer who
    # cannot read the source script still understands what was cited.
    translation_gloss: str = Field(default="", max_length=300)

    @field_validator("mapping_rationale", "translation_gloss", mode="before")
    @classmethod
    def _clip_prose(cls, v: object) -> object:
        """A live model occasionally overruns the 300-char methodology cap on these
        GENERATED-prose fields; clip instead of failing the whole run (a lost tail
        of a rationale costs nothing — a crashed slice costs everything). The
        verbatim excerpt is deliberately NOT clipped: source quotes must never be
        silently altered."""
        if isinstance(v, str) and len(v) > 300:
            return v[:297] + "..."
        return v


class LlmMappingResponse(BaseModel):
    provisions: list[LlmProvision] = Field(default_factory=list)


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
