"""Pipeline runner — wires the nodes and assembles a PipelineResult."""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

from ardea.config import load_known_provisions
from ardea.container import Container
from ardea.domain.models import (
    CostEstimate,
    Document,
    DocumentType,
    OutputRow,
    Pillar,
    PipelineResult,
    ReviewStatus,
    SourceSpan,
    VerifiedMapping,
)
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.pipeline.nodes import map_documents

# Rejected mappings never reach output; everything else is exported with a status note.
_NOTE_STATUS = {
    ReviewStatus.REVIEW: "queued_for_review",
    ReviewStatus.CONFLICT: "conflict_needs_legal_review",
}

_PDF_TYPES = (DocumentType.PDF_NATIVE, DocumentType.PDF_SCANNED)
_CONTEXT_PAD = 160  # chars of source text on each side of the cited span (raw_context)
_SECTION_NUM_RE = re.compile(r"(\d{1,3}[A-Z]?)")


def _location_reference(document: Document, span: SourceSpan) -> str:
    """Slide-15 Location Reference: ``page N`` for PDFs, a deep link for HTML.

    For HTML the reference is ``path#anchor`` when the source markup carries an
    id for the cited section (so a reviewer jumps straight to the clause), and
    degrades to ``path · Section N`` when it does not — never a fabricated anchor.
    """
    if span.page:
        return f"page {span.page}"
    path = urlparse(document.source_url).path or document.source_url
    match = _SECTION_NUM_RE.search(span.article_ref or "")
    anchor = document.anchors.get(match.group(1)) if match else None
    if anchor:
        return f"{path}#{anchor}"
    if span.article_ref and span.article_ref != "(document)":
        return f"{path} · {span.article_ref}"
    return path


def _row(vm: VerifiedMapping, document: Document) -> OutputRow:
    span = vm.mapping.source_span
    notes = []
    if document.ocr_cer is not None and document.ocr_cer > 0.05:
        notes.append(f"ocr_cer={document.ocr_cer:.3f}")
    if vm.status in _NOTE_STATUS:
        notes.append(_NOTE_STATUS[vm.status])
    if vm.notes:
        notes.append(vm.notes)
    # raw_context: the source-text window the mapping was drawn from, so the
    # technical judge can confirm the verbatim snippet against its surroundings.
    raw_context = document.text[
        max(0, span.char_start - _CONTEXT_PAD) : span.char_end + _CONTEXT_PAD
    ].strip()
    return OutputRow(
        economy=document.country,
        law_name=document.title,
        law_number=document.law_number or "",
        last_amended=document.last_amended or "",
        indicator_id=vm.mapping.indicator_code,
        article_section=span.article_ref,
        discovery_tag=vm.discovery_tag,
        location_reference=_location_reference(document, span),
        verbatim_snippet=span.verbatim_excerpt,
        mapping_rationale=vm.mapping.mapping_rationale,
        source_url=document.source_url,
        confidence=vm.mapping.confidence,
        notes="; ".join(notes),
        ocr_quality_cer=document.ocr_cer,
        source_pdf_path=document.source_path if document.doc_type in _PDF_TYPES else None,
        raw_context=raw_context,
        reasoning_trace=vm.mapping.reasoning_trace,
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

    seen: set[tuple[str, str, str]] = set()
    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        source_doc = docs_by_id.get(vm.document_id)
        if source_doc is None:
            continue
        row = _row(vm, source_doc)
        # Dedup: the same Act reached via two URLs (e.g. a landing page and its
        # /text or PDF view) yields the same provision twice. Key on the citation
        # itself so genuine distinct mappings are kept.
        key = (row.indicator_id, row.article_section, " ".join(row.verbatim_snippet.split()))
        if key in seen:
            continue
        seen.add(key)
        result.rows.append(row)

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
