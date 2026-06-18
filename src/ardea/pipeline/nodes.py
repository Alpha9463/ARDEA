"""Pipeline nodes: discover -> ingest -> map.

Each node is a plain, typed function over the container's ports. (A LangGraph
ReAct agent wraps the discovery node for autonomous, multi-hop crawling in the
live profile — roadmap step 6; the contract here stays the same.)
"""

from __future__ import annotations

from ardea.adapters.embed import cosine
from ardea.container import Container
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.indicators import IndicatorSpec
from ardea.domain.models import (
    AuthorityStatus,
    Binding,
    Chunk,
    DiscoveredSource,
    DiscoveryTag,
    Document,
    Pillar,
    ProvisionMapping,
    ReviewStatus,
    SourceSpan,
    VerifiedMapping,
)
from ardea.domain.verification import verify_excerpt
from ardea.llm_contract import (
    MAPPING_SYSTEM,
    LlmMappingResponse,
    build_mapping_prompt,
)
from ardea.ports import LlmUsage

AUTO_ACCEPT_CONFIDENCE = 0.75


def discover(container: Container, country: str, pillar: Pillar) -> list[DiscoveredSource]:
    """L1: seed + (optionally) search, then gate to authoritative sources."""
    sources: dict[str, DiscoveredSource] = {}
    for seed in container.search.seeds(country):
        verdict = container.authority.judge(seed.url, country)
        if verdict.status is AuthorityStatus.AUTHORITATIVE:
            seed.binding = verdict.binding if verdict.binding != Binding.UNKNOWN else seed.binding
            sources[seed.url] = seed
            container.trace.event("source.accepted", url=seed.url, via=seed.discovered_via)
        else:
            container.trace.event("source.quarantined", url=seed.url, reason=verdict.reason)
    return list(sources.values())


def ingest(container: Container, sources: list[DiscoveredSource], country: str) -> list[Document]:
    """L2: fetch + type-route + normalise + chunk + persist. Returns documents.

    Only binding (primary-law) sources are mapped; guidance is retained as
    context but never cited as authority.
    """
    documents: list[Document] = []
    for source in sources:
        if source.binding is not Binding.BINDING:
            continue
        raw = container.crawler.fetch(source.url)
        document = container.extractor.extract(raw, country)
        document.binding = source.binding
        chunks = container.extractor.chunk(document)
        container.store.save_document(document)
        container.store.save_chunks(chunks)
        container.trace.event("document.ingested", url=source.url, chunks=len(chunks))
        documents.append(document)
    return documents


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
                {"code": s.code, "name": s.name, "definition": s.definition, "keywords": s.keywords}
                for s in candidates
            ]
            prompt = build_mapping_prompt(chunk.text, payload)
            raw, usage = container.llm.structured_generate(
                system=MAPPING_SYSTEM, prompt=prompt, schema=LlmMappingResponse
            )
            total = total + usage
            response = LlmMappingResponse.model_validate(raw)

            for prov in response.provisions:
                spec = by_code.get(prov.indicator_code)
                if spec is None:  # model invented an out-of-set code -> drop
                    continue
                verified.append(
                    _verify_and_route(container, document, chunk, prov, spec, country, known)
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
) -> VerifiedMapping:
    # `prov` is an LlmProvision; read fields structurally to avoid import cycle.
    excerpt = getattr(prov, "verbatim_excerpt", "")
    rationale = getattr(prov, "mapping_rationale", "")
    conflict = bool(getattr(prov, "conflict_detected", False))
    reasoning = getattr(prov, "reasoning_trace", "")
    confidence = float(getattr(prov, "confidence", 0.0))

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
    )

    if not outcome.ok:
        return VerifiedMapping(
            document_id=document.id,
            mapping=mapping,
            status=ReviewStatus.REJECTED,
            verbatim_ok=False,
            notes=f"verbatim_check_failed:{outcome.reason}",
        )

    classifier = container.verifier.agrees(
        outcome.canonical_excerpt or excerpt, spec.code, spec.definition
    )
    status = _route(confidence, conflict, classifier)
    tag = known.classify(country, document.title, chunk.article_ref)
    return VerifiedMapping(
        document_id=document.id,
        mapping=mapping,
        status=status,
        verbatim_ok=True,
        classifier_agrees=classifier,
        discovery_tag=tag,
    )


def _route(confidence: float, conflict: bool, classifier: bool | None) -> ReviewStatus:
    if conflict or classifier is False:
        return ReviewStatus.CONFLICT
    if confidence >= AUTO_ACCEPT_CONFIDENCE:
        return ReviewStatus.AUTO_ACCEPT
    return ReviewStatus.REVIEW


def discovery_tag_default() -> DiscoveryTag:
    return DiscoveryTag.NEW
