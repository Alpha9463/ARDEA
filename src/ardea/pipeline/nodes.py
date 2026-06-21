"""Mapping node (L4): semantic filter -> constrained LLM -> verify -> route.

Discovery (L1) lives in :mod:`ardea.pipeline.discovery`; this module turns the
documents it returns into verified indicator mappings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

from ardea.adapters.embed import cosine
from ardea.container import Container
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import (
    Chunk,
    Coverage,
    DataType,
    Document,
    Pillar,
    ProvisionMapping,
    ReviewStatus,
    SourceSpan,
    VerifiedMapping,
)
from ardea.domain.relevance import assess_relevance
from ardea.domain.verification import verify_excerpt
from ardea.llm_contract import (
    MAPPING_SYSTEM,
    LlmMappingResponse,
    build_mapping_prompt,
)
from ardea.ports import LlmUsage

_E = TypeVar("_E", bound=Enum)

AUTO_ACCEPT_CONFIDENCE = 0.75
# A scan dirtier than this CER proxy cannot be auto-accepted: the text it yields
# is too unreliable to trust as final without a human glance, even when the
# mapper is confident. Matches the note threshold the runner surfaces.
OCR_CER_REVIEW_THRESHOLD = 0.05


# Pass-1 ranking: semantics must dominate keyword overlap (RDTII methodology).
# A keyword-only hit can nudge rank WITHIN its tier but never cross into the
# semantic-match tier — the tier bonus (1.0) dwarfs the max keyword contribution
# (_KEYWORD_RANK_WEIGHT · 1.0 = 0.1) — so an irrelevant clause that merely shares
# vocabulary (the "State Water Supply Fund" trap) can never outrank a semantically
# relevant indicator.
_KEYWORD_RANK_WEIGHT = 0.1
_SEMANTIC_TIER_BONUS = 1.0
# Once a GENUINE semantic match is present for a chunk, a keyword-only candidate
# below this fraction of the semantic threshold is dropped as vocabulary
# coincidence. Relative-and-conditional by design: with the offline hash embedder
# (cosines never reach the threshold) no semantic match exists, so the gate is
# inert and the keyword recall-guard is fully preserved — it only bites with real
# embeddings, exactly when there is a semantic signal to defer to.
_KEYWORD_ONLY_FLOOR_RATIO = 0.6


@dataclass(frozen=True)
class RankedCandidate:
    """A Pass-1 indicator candidate with separated semantic + keyword sub-scores.

    ``final_rank`` is semantic-dominated (see the module constants): sorting by it
    descending puts every semantic match above every keyword-only hit, with the
    keyword sub-score breaking near-ties within a tier."""

    spec: IndicatorSpec
    semantic: float  # cosine(chunk, indicator) in [-1, 1]
    keyword: float  # fraction of the indicator's keywords present in the chunk [0, 1]
    final_rank: float


def _rank_candidates(
    container: Container, chunk: Chunk, specs: list[IndicatorSpec], spec_vectors: list[list[float]]
) -> list[RankedCandidate]:
    """Pass-1 filter + ranking: admit on ``cosine >= threshold OR keyword hit``
    (recall guard), score each with separated semantic/keyword sub-scores so
    semantics dominate, apply the semantic floor, and return ranked best-first."""
    chunk_vec = container.embedder.embed([chunk.text])[0]
    text_low = chunk.text.lower()
    threshold = container.registry.semantic_threshold
    ranked: list[RankedCandidate] = []
    for spec, vec in zip(specs, spec_vectors, strict=True):
        semantic = cosine(chunk_vec, vec)
        keywords = spec.keywords or []
        matched = sum(1 for kw in keywords if kw.lower() in text_low)
        keyword = matched / len(keywords) if keywords else 0.0
        semantic_hit = semantic >= threshold
        if not (semantic_hit or matched):
            continue
        final_rank = (
            semantic
            + _KEYWORD_RANK_WEIGHT * keyword
            + (_SEMANTIC_TIER_BONUS if semantic_hit else 0.0)
        )
        # Store the RAW cosine so admission (semantic_hit, above) and the floor gate
        # (below) decide on the same value — rounding only at display/serialization
        # time, never for the threshold comparison.
        ranked.append(RankedCandidate(spec, semantic, keyword, final_rank))
    if any(c.semantic >= threshold for c in ranked):
        floor = threshold * _KEYWORD_ONLY_FLOOR_RATIO
        ranked = [c for c in ranked if c.semantic >= threshold or c.semantic >= floor]
    ranked.sort(key=lambda c: c.final_rank, reverse=True)
    return ranked


def map_documents(
    container: Container,
    country: str,
    pillar: Pillar,
    documents: list[Document],
    known: KnownProvisionIndex,
) -> tuple[list[VerifiedMapping], LlmUsage]:
    """L4: semantic filter -> constrained LLM -> verbatim verify -> route."""
    specs = container.registry.regulatory_for_pillar(pillar)
    spec_vectors = container.embedder.embed([f"{s.name}. {s.definition}" for s in specs])
    by_code = {s.code: s for s in specs}

    verified: list[VerifiedMapping] = []
    total = LlmUsage()

    for document in documents:
        for chunk in container.extractor.chunk(document):
            ranked = _rank_candidates(container, chunk, specs, spec_vectors)
            if not ranked:
                continue
            rank_by_code = {rc.spec.code: rc for rc in ranked}
            payload: list[dict[str, object]] = [
                {
                    "code": rc.spec.code,
                    "name": rc.spec.name,
                    "definition": rc.spec.definition,
                    "keywords": rc.spec.keywords,
                    # Scope rules so the model can classify coverage / data_type and
                    # honour carve-outs + precedence, not just match on name.
                    "scope_notes": rc.spec.scope_notes,
                    "scoring": rc.spec.scoring,
                    "precedence_rule": rc.spec.precedence_rule,
                }
                for rc in ranked
            ]
            prompt = build_mapping_prompt(chunk.text, payload)
            raw, usage = container.llm.structured_generate(
                system=MAPPING_SYSTEM, prompt=prompt, schema=LlmMappingResponse
            )
            total = total + usage
            # Which model actually served this chunk's call — the primary, or the
            # open-weights fallback if the primary errored (FallbackLlm sets it).
            served_by = usage.model or container.llm.model_id
            response = LlmMappingResponse.model_validate(raw)
            raw_json = json.dumps(raw, ensure_ascii=False, indent=2)

            for prov in response.provisions:
                spec = by_code.get(prov.indicator_code)
                if spec is None:  # model invented an out-of-set code -> drop
                    continue
                vm = _verify_and_route(
                    container, document, chunk, prov, spec, country, known, prompt, raw_json
                )
                # Reveal the Pass-1 ranking sub-scores + which model served the call.
                rc = rank_by_code.get(prov.indicator_code)
                if rc is not None:
                    vm.semantic_score = round(rc.semantic, 4)
                    vm.keyword_score = round(rc.keyword, 4)
                vm.served_by = served_by
                verified.append(vm)
                # Stream each verified mapping so a live run reveals provisions as
                # they are mapped (the SSE run endpoint relays this).
                container.trace.event(
                    "mapping.verified",
                    indicator=vm.mapping.indicator_code,
                    article=vm.mapping.source_span.article_ref,
                    status=vm.status.value,
                    tag=vm.discovery_tag.value,
                    verbatim_ok=vm.verbatim_ok,
                    # Scope + verification signals so the live cards show what the
                    # mapper decided, not just a counter.
                    coverage=vm.mapping.coverage.value,
                    data_type=vm.mapping.data_type.value,
                    relevance=vm.mapping.relevance,
                    confidence=vm.mapping.confidence,
                    conflict_detected=vm.mapping.conflict_detected,
                    classifier_agrees=vm.classifier_agrees,
                    excerpt=vm.mapping.source_span.verbatim_excerpt,
                    notes=vm.notes,
                    # Reveal Pass-1 ranking (semantics-dominate) + per-call model.
                    semantic_score=vm.semantic_score,
                    keyword_score=vm.keyword_score,
                    served_by=vm.served_by,
                )
    return verified, total


def _verify_and_route(
    container: Container,
    document: Document,
    chunk: Chunk,
    prov: object,
    spec: IndicatorSpec,
    country: str,
    known: KnownProvisionIndex,
    llm_prompt: str = "",
    llm_response: str = "",
) -> VerifiedMapping:
    # `prov` is an LlmProvision; read fields structurally to avoid import cycle.
    excerpt = getattr(prov, "verbatim_excerpt", "")
    rationale = getattr(prov, "mapping_rationale", "")
    conflict = bool(getattr(prov, "conflict_detected", False))
    reasoning = getattr(prov, "reasoning_trace", "")
    confidence = float(getattr(prov, "confidence", 0.0))
    coverage = _coerce(getattr(prov, "coverage", ""), Coverage, Coverage.UNKNOWN)
    data_type = _coerce(getattr(prov, "data_type", ""), DataType, DataType.UNKNOWN)
    sector = str(getattr(prov, "sector", "") or "")
    # Relevance is the in-RDTII-scope signal, kept separate from extraction
    # confidence; the gate enforces the government-data carve-out as a backstop.
    # Pass None when the model emitted no relevance so an explicit 0.0 ("out of
    # scope") is NOT conflated with a silent field (which assumes in-scope).
    raw_relevance = getattr(prov, "relevance", None)
    scope = assess_relevance(
        spec, excerpt, float(raw_relevance) if raw_relevance is not None else None
    )

    outcome = verify_excerpt(excerpt, document.text)
    span_start = outcome.char_start or chunk.char_start
    # Pinpoint page: prefer the chunk's unambiguous single-page tag, else map the
    # cited excerpt's char offset to its true page via the multi-page offset map.
    page = chunk.page or document.page_for_offset(span_start)
    mapping = ProvisionMapping(
        indicator_code=spec.code,
        source_span=SourceSpan(
            article_ref=chunk.article_ref,
            char_start=span_start,
            char_end=outcome.char_end or chunk.char_end,
            verbatim_excerpt=outcome.canonical_excerpt or excerpt,
            page=page,
        ),
        mapping_rationale=rationale,
        conflict_detected=conflict,
        reasoning_trace=reasoning,
        confidence=confidence,
        coverage=coverage,
        sector=sector,
        data_type=data_type,
        relevance=scope.relevance,
    )

    if not outcome.ok:
        return VerifiedMapping(
            document_id=document.id,
            mapping=mapping,
            status=ReviewStatus.REJECTED,
            verbatim_ok=False,
            notes=f"verbatim_check_failed:{outcome.reason}",
            llm_prompt=llm_prompt,
            llm_response=llm_response,
        )

    classifier = container.verifier.agrees(
        outcome.canonical_excerpt or excerpt, spec.code, spec.definition
    )
    status = _route(confidence, conflict, classifier)
    # OCR quality gate: a poor scan (CER above the proxy threshold) is never
    # auto-accepted, however confident the mapper is — downgrade to human review
    # so a garbled source cannot slip through as final. The runner surfaces the
    # CER value in the row notes.
    if (
        status is ReviewStatus.AUTO_ACCEPT
        and document.ocr_cer is not None
        and document.ocr_cer > OCR_CER_REVIEW_THRESHOLD
    ):
        status = ReviewStatus.REVIEW
    # Scope gate: an out-of-scope clause (e.g. a government-data carve-out) is
    # never auto-accepted — it is flagged for review and excluded from scoring.
    note_parts: list[str] = []
    if not scope.in_scope and status is ReviewStatus.AUTO_ACCEPT:
        status = ReviewStatus.REVIEW
    if not scope.in_scope:
        note_parts.append(scope.reason)
    tag = known.classify(country, document.title, chunk.article_ref)
    if document.discovered_via != "seed":
        note_parts.append(f"discovered_via={document.discovered_via}")
    return VerifiedMapping(
        document_id=document.id,
        mapping=mapping,
        status=status,
        verbatim_ok=True,
        classifier_agrees=classifier,
        discovery_tag=tag,
        notes="; ".join(note_parts),
        llm_prompt=llm_prompt,
        llm_response=llm_response,
    )


def _coerce(value: object, enum: type[_E], default: _E) -> _E:
    """Best-effort coerce a model-emitted string into an enum, else the default."""
    try:
        return enum(str(value).strip().lower())
    except ValueError:
        return default


def _route(confidence: float, conflict: bool, classifier: bool | None) -> ReviewStatus:
    if conflict or classifier is False:
        return ReviewStatus.CONFLICT
    if confidence >= AUTO_ACCEPT_CONFIDENCE:
        return ReviewStatus.AUTO_ACCEPT
    return ReviewStatus.REVIEW
