"""Pipeline runner — wires the nodes and assembles a PipelineResult."""

from __future__ import annotations

import time

from ardea.config import load_known_provisions
from ardea.container import Container
from ardea.domain.models import (
    CostEstimate,
    Document,
    OutputRow,
    Pillar,
    PipelineResult,
    ReviewStatus,
    VerifiedMapping,
)
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.pipeline.nodes import map_documents

# Rejected mappings never reach output; everything else is exported with a status note.
_NOTE_STATUS = {
    ReviewStatus.REVIEW: "queued_for_review",
    ReviewStatus.CONFLICT: "conflict_needs_legal_review",
}


def _row(vm: VerifiedMapping, document: Document) -> OutputRow:
    span = vm.mapping.source_span
    notes = []
    if document.ocr_cer is not None and document.ocr_cer > 0.05:
        notes.append(f"ocr_cer={document.ocr_cer:.3f}")
    if vm.status in _NOTE_STATUS:
        notes.append(_NOTE_STATUS[vm.status])
    if vm.notes:
        notes.append(vm.notes)
    return OutputRow(
        economy=document.country,
        law_name=document.title,
        law_number=document.law_number or "",
        last_amended=document.last_amended or "",
        indicator_id=vm.mapping.indicator_code,
        article_section=span.article_ref,
        discovery_tag=vm.discovery_tag,
        location_reference=(f"page {span.page}" if span.page else ""),
        verbatim_snippet=span.verbatim_excerpt,
        mapping_rationale=vm.mapping.mapping_rationale,
        source_url=document.source_url,
        confidence=vm.mapping.confidence,
        notes="; ".join(notes),
    )


def run_pipeline(container: Container, country: str, pillar: Pillar) -> PipelineResult:
    started = time.perf_counter()
    result = PipelineResult(
        country=country.upper(),
        pillar=pillar,
        taxonomy_profile=container.registry.profile,
    )

    discovered = DiscoveryAgent(container).run(country, pillar)
    result.sources = discovered.sources

    documents = discovered.documents
    for document in documents:
        container.store.save_document(document)
        container.store.save_chunks(container.extractor.chunk(document))
    docs_by_id = {d.id: d for d in documents}

    known = load_known_provisions(country)
    verified, usage = map_documents(container, country, pillar, documents, known)
    result.verified = verified

    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        source_doc = docs_by_id.get(vm.document_id)
        if source_doc is not None:
            result.rows.append(_row(vm, source_doc))

    elapsed = time.perf_counter() - started
    cpm = container.cost_per_mtok
    result.cost = CostEstimate(
        model_version=container.model_version,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        usd=round(
            usage.input_tokens / 1_000_000 * cpm["input"]
            + usage.output_tokens / 1_000_000 * cpm["output"],
            6,
        ),
        documents=len(documents),
        seconds=round(elapsed, 3),
    )
    result.finished_at = result.started_at
    return result
