"""Mapping node (L4): semantic filter -> constrained LLM -> verify -> route.

Discovery (L1) lives in :mod:`ardea.pipeline.discovery`; this module turns the
documents it returns into verified indicator mappings.
"""

from __future__ import annotations

import json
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


def _candidate_indicators(
    container: Container, chunk: Chunk, specs: list[IndicatorSpec], spec_vectors: list[list[float]]
) -> list[IndicatorSpec]:
    """Pass-1 filter: cosine >= threshold OR a keyword hit (recall guard)."""
    chunk_vec = container.embedder.embed([chunk.text])[0]
    text_low = chunk.text.lower()
    threshold = container.registry.semantic_threshold
    out: list[IndicatorSpec] = []
    for spec, vec in zip(specs, spec_vectors, strict=True):
        score = cosine(chunk_vec, vec)
        keyword_hit = any(kw.lower() in text_low for kw in spec.keywords)
        if score >= threshold or keyword_hit:
            out.append(spec)
    return out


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
            candidates = _candidate_indicators(container, chunk, specs, spec_vectors)
            if not candidates:
                continue
            payload: list[dict[str, object]] = [
                {
                    "code": s.code,
                    "name": s.name,
                    "definition": s.definition,
                    "keywords": s.keywords,
                    # Scope rules so the model can classify coverage / data_type and
                    # honour carve-outs + precedence, not just match on name.
                    "scope_notes": s.scope_notes,
                    "scoring": s.scoring,
                    "precedence_rule": s.precedence_rule,
                }
                for s in candidates
            ]
            prompt = build_mapping_prompt(chunk.text, payload)
            raw, usage = container.llm.structured_generate(
                system=MAPPING_SYSTEM, prompt=prompt, schema=LlmMappingResponse
            )
            total = total + usage
            response = LlmMappingResponse.model_validate(raw)
            raw_json = json.dumps(raw, ensure_ascii=False, indent=2)

            for prov in response.provisions:
                spec = by_code.get(prov.indicator_code)
                if spec is None:  # model invented an out-of-set code -> drop
                    continue
                vm = _verify_and_route(
                    container, document, chunk, prov, spec, country, known, prompt, raw_json
                )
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
    mapping = ProvisionMapping(
        indicator_code=spec.code,
        source_span=SourceSpan(
            article_ref=chunk.article_ref,
            char_start=outcome.char_start or chunk.char_start,
            char_end=outcome.char_end or chunk.char_end,
            verbatim_excerpt=outcome.canonical_excerpt or excerpt,
            page=chunk.page,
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
