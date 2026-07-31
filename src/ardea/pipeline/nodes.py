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
from ardea.adapters.llm import LlmUnreachableError
from ardea.container import Container
from ardea.domain.confidence import ConfidenceSignals, calibrate_confidence
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.language import is_foreign_script
from ardea.domain.models import (
    Chunk,
    Coverage,
    DataType,
    Document,
    EconomyScope,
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
    # Foreign-language chunk: the English keywords can't match and the hash embedder
    # can't relate Thai/Chinese/Russian text to English indicator definitions, so
    # Pass-1 would admit nothing and the chunk would never reach the (multilingual)
    # mapper. Admit every indicator unranked and let the LLM judge relevance itself.
    if is_foreign_script(chunk.text):
        return [RankedCandidate(spec, 0.0, 0.0, 0.0) for spec in specs]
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
    admit_all: bool = False,
) -> tuple[list[VerifiedMapping], LlmUsage]:
    """L4: semantic filter -> constrained LLM -> verbatim verify -> route.

    ``admit_all`` (raw-provision mode): when Pass-1 admits no candidate for a
    chunk, admit every indicator unranked instead of skipping it — the user
    asserted the pasted text is relevant, so the LLM must get to judge it."""
    specs = container.registry.regulatory_for_pillar(pillar)
    spec_vectors = container.embedder.embed([f"{s.name}. {s.definition}" for s in specs])
    by_code = {s.code: s for s in specs}

    verified: list[VerifiedMapping] = []
    total = LlmUsage()
    chunk_failures = 0
    chunk_successes = 0
    last_chunk_error: Exception | None = None

    for document in documents:
        for chunk in container.extractor.chunk(document):
            ranked = _rank_candidates(container, chunk, specs, spec_vectors)
            if not ranked and admit_all:
                # A pasted clause can miss every phrase keyword AND the hash-embedder
                # threshold at once; admit everything unranked and let the (verbatim-
                # gated) mapper decide — the same escape the foreign-script path takes.
                ranked = [RankedCandidate(spec, 0.0, 0.0, 0.0) for spec in specs]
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
            try:
                raw, usage = container.llm.structured_generate(
                    system=MAPPING_SYSTEM, prompt=prompt, schema=LlmMappingResponse
                )
            except LlmUnreachableError:
                raise  # the endpoint is down — abort loudly (CLI prints the fix)
            except Exception as exc:
                # One chunk's provider failure (truncation that survived retries, a
                # transient 5xx, a malformed payload with no fallback configured)
                # must degrade to "this chunk yields nothing", never kill the whole
                # economy run — a live dress-rehearsal failure mode (#43).
                chunk_failures += 1
                last_chunk_error = exc
                container.trace.event(
                    "map.chunk_failed",
                    source_url=document.source_url,
                    article_ref=chunk.article_ref,
                    error=f"{type(exc).__name__}: {exc}",
                )
                continue
            chunk_successes += 1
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
                # Thread the Pass-1 candidate so calibration can corroborate with the
                # semantic + keyword sub-scores (issue #36).
                rc = rank_by_code.get(prov.indicator_code)
                vm = _verify_and_route(
                    container, document, chunk, prov, spec, country, known, prompt, raw_json, rc
                )
                # Reveal the Pass-1 ranking sub-scores + which model served the call.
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
                    self_reported_confidence=vm.mapping.self_reported_confidence,
                    confidence_rationale=vm.confidence_rationale,
                    conflict_detected=vm.mapping.conflict_detected,
                    classifier_agrees=vm.classifier_agrees,
                    excerpt=vm.mapping.source_span.verbatim_excerpt,
                    notes=vm.notes,
                    # Reveal Pass-1 ranking (semantics-dominate) + per-call model.
                    semantic_score=vm.semantic_score,
                    keyword_score=vm.keyword_score,
                    served_by=vm.served_by,
                )
    # Every chunk failed and none succeeded: the provider is effectively dead for
    # this run — surface the real error instead of returning a silently empty result.
    if chunk_failures and not chunk_successes and last_chunk_error is not None:
        raise last_chunk_error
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
    ranked: RankedCandidate | None = None,
) -> VerifiedMapping:
    # `prov` is an LlmProvision; read fields structurally to avoid import cycle.
    excerpt = getattr(prov, "verbatim_excerpt", "")
    rationale = getattr(prov, "mapping_rationale", "")
    conflict = bool(getattr(prov, "conflict_detected", False))
    reasoning = getattr(prov, "reasoning_trace", "")
    # The model's RAW self-report; the stored `confidence` becomes the CALIBRATED
    # value derived from corroboration signals below (issue #36).
    self_reported = float(getattr(prov, "confidence", 0.0))
    coverage = _coerce(getattr(prov, "coverage", ""), Coverage, Coverage.UNKNOWN)
    data_type = _coerce(getattr(prov, "data_type", ""), DataType, DataType.UNKNOWN)
    economy_scope = _coerce(getattr(prov, "economy_scope", ""), EconomyScope, EconomyScope.UNKNOWN)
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
        confidence=0.0,  # set from calibration below
        self_reported_confidence=self_reported,
        coverage=coverage,
        sector=sector,
        data_type=data_type,
        economy_scope=economy_scope,
        relevance=scope.relevance,
    )

    # Pass-1 corroboration sub-scores (semantic cosine, keyword overlap), when a
    # candidate was threaded; absent in direct-call paths (treated as neutral).
    semantic = ranked.semantic if ranked is not None else None
    keyword = ranked.keyword if ranked is not None else None
    threshold = container.registry.semantic_threshold

    if not outcome.ok:
        # Verbatim failure is a hard gate -> calibrated confidence 0.0.
        calib = calibrate_confidence(
            ConfidenceSignals(
                verbatim_ok=False,
                relevance=scope.relevance,
                self_reported=self_reported,
                classifier_agrees=None,
                conflict_detected=conflict,
                semantic=semantic,
                keyword=keyword,
                semantic_threshold=threshold,
            )
        )
        mapping.confidence = calib.value
        return VerifiedMapping(
            document_id=document.id,
            mapping=mapping,
            status=ReviewStatus.REJECTED,
            verbatim_ok=False,
            notes=f"verbatim_check_failed:{outcome.reason}",
            confidence_rationale=calib.rationale,
            llm_prompt=llm_prompt,
            llm_response=llm_response,
        )

    classifier = container.verifier.agrees(
        outcome.canonical_excerpt or excerpt, spec.code, spec.definition
    )
    # Calibrated, evidence-derived confidence (issue #36): pool the corroboration
    # signals instead of trusting the model's self-report. Routing decides against
    # the CALIBRATED value so auto-accept requires real corroboration.
    calib = calibrate_confidence(
        ConfidenceSignals(
            verbatim_ok=True,
            relevance=scope.relevance,
            self_reported=self_reported,
            classifier_agrees=classifier,
            conflict_detected=conflict,
            semantic=semantic,
            keyword=keyword,
            semantic_threshold=threshold,
        )
    )
    mapping.confidence = calib.value
    status = _route(calib.value, conflict, classifier)
    # OCR quality gate: a poor scan (CER above the proxy threshold) is never
    # auto-accepted, however confident the mapper is — downgrade to human review
    # so a garbled source cannot slip through as final. The runner surfaces the
    # CER value in the row notes.
    ocr_garble = document.ocr_cer is not None and document.ocr_cer > OCR_CER_REVIEW_THRESHOLD
    if status is ReviewStatus.AUTO_ACCEPT and ocr_garble:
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
    # English gloss of a non-English excerpt (#51): the verbatim snippet stays in
    # the original script (the gate rejects translations), so the reviewer-facing
    # translation travels in Notes.
    gloss = " ".join(str(getattr(prov, "translation_gloss", "") or "").split())
    if gloss:
        note_parts.append(f"EN gloss: {gloss}")
    flag_for_review = _legal_ambiguity_flag(status, scope.in_scope, ocr_garble)
    return VerifiedMapping(
        document_id=document.id,
        mapping=mapping,
        status=status,
        verbatim_ok=True,
        classifier_agrees=classifier,
        discovery_tag=tag,
        flag_for_review=flag_for_review,
        notes="; ".join(note_parts),
        confidence_rationale=calib.rationale,
        llm_prompt=llm_prompt,
        llm_response=llm_response,
    )


def _coerce(value: object, enum: type[_E], default: _E) -> _E:
    """Best-effort coerce a model-emitted string into an enum, else the default."""
    try:
        return enum(str(value).strip().lower())
    except ValueError:
        return default


def _legal_ambiguity_flag(status: ReviewStatus, in_scope: bool, ocr_garble: bool) -> bool:
    """The policy `Flag for Review` boolean (#70): True only for a SUBSTANTIVE reason
    a human should look — a conflicting / classifier-disagreed mapping (CONFLICT), an
    out-of-scope carve-out, or a garbled OCR source. Deliberately NOT set for a
    verbatim-verified, in-scope, non-conflicting mapping that is merely below
    auto-accept confidence: that precision-first conservatism is carried by the
    separate `needs_verification` signal, so flags stay selective and meaningful."""
    return status is ReviewStatus.CONFLICT or not in_scope or ocr_garble


def _route(confidence: float, conflict: bool, classifier: bool | None) -> ReviewStatus:
    if conflict or classifier is False:
        return ReviewStatus.CONFLICT
    if confidence >= AUTO_ACCEPT_CONFIDENCE:
        return ReviewStatus.AUTO_ACCEPT
    return ReviewStatus.REVIEW
