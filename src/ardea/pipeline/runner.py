"""Pipeline runner — wires the nodes and assembles a PipelineResult."""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

from ardea.config import load_commitments, load_known_provisions
from ardea.container import Container
from ardea.domain.commitments import commitment_rows, score_commitments
from ardea.domain.countries import official_name
from ardea.domain.discovery import parse_law_number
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
from ardea.domain.references import cite_ref, non_operative_reason
from ardea.domain.relevance import IN_SCOPE_THRESHOLD
from ardea.domain.scoring import Evidence, score_indicator, score_pillar
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.pipeline.nodes import map_documents
from ardea.ports import RawContent

# Rejected mappings never reach output; everything else is exported with a status note.
_NOTE_STATUS = {
    ReviewStatus.REVIEW: "queued_for_review",
    ReviewStatus.CONFLICT: "conflict_needs_legal_review",
}

_PDF_TYPES = (DocumentType.PDF_NATIVE, DocumentType.PDF_SCANNED)
_CONTEXT_PAD = 160  # chars of source text on each side of the cited span (raw_context)
_SECTION_NUM_RE = re.compile(r"(\d{1,3}[A-Z]?)")
_PILLAR_RE = re.compile(r"P(\d+)")
# Statuses that mean a human should look before this row is trusted as final.
_FLAG_STATUSES = (ReviewStatus.REVIEW, ReviewStatus.CONFLICT)

# Upper bound on a pasted raw provision (≈ a long statute chapter). Bounds the
# per-chunk LLM fan-out of the raw-text path so an oversized paste can't drive
# uncapped model calls on a live key; enforced at both entry points (CLI + API).
MAX_PROVISION_CHARS = 50_000


def _pillar_of(indicator_code: str) -> int:
    """6 from 'P6-I1'; 0 if the code is malformed."""
    m = _PILLAR_RE.match(indicator_code)
    return int(m.group(1)) if m else 0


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
    m = vm.mapping
    return OutputRow(
        # The template requires the official UN economy name, not the ISO code.
        # Internal lookups stay keyed by `document.country` (the code).
        economy=official_name(document.country),
        law_name=document.title,
        law_number=document.law_number or "",
        last_amended=document.last_amended or "",
        pillar=_pillar_of(m.indicator_code),
        indicator_id=m.indicator_code,
        coverage=m.coverage,
        sector=m.sector,
        # Section-level ref refined to the paragraph actually quoted, e.g.
        # "Section 26" -> "Section 26(1)" (template: never write just "Art. 26").
        # The full document text + the excerpt's offset let cite_ref recover the
        # governing subsection from SOURCE CONTEXT when a live model quotes
        # mid-provision (so the excerpt itself carries no leading marker).
        article_section=cite_ref(
            span.article_ref,
            span.verbatim_excerpt,
            source_text=document.text,
            offset=span.char_start,
        ),
        discovery_tag=vm.discovery_tag,
        location_reference=_location_reference(document, span),
        verbatim_snippet=span.verbatim_excerpt,
        mapping_rationale=m.mapping_rationale,
        source_url=document.source_url,
        confidence=m.confidence,
        relevance=m.relevance,
        flag_for_review=vm.status in _FLAG_STATUSES,
        source_urls=[document.source_url],
        law_names=[document.title] if document.title else [],
        notes="; ".join(notes),
        ocr_quality_cer=document.ocr_cer,
        source_pdf_path=document.source_path if document.doc_type in _PDF_TYPES else None,
        raw_context=raw_context,
        reasoning_trace=m.reasoning_trace,
        semantic_score=vm.semantic_score,
        keyword_score=vm.keyword_score,
        served_by=vm.served_by,
        self_reported_confidence=m.self_reported_confidence,
        confidence_rationale=vm.confidence_rationale,
    )


def _merge_sources(into: OutputRow, other: OutputRow) -> None:
    """Fold a duplicate provision's law + URL into the kept row (de-duplicated).

    A human-review signal must survive consolidation: if any contributing instrument
    was flagged (e.g. a scanned twin downgraded to review), the merged row stays
    flagged and keeps that instrument's note."""
    for url in other.all_urls():
        if url and url not in into.source_urls:
            into.source_urls.append(url)
    for law in other.all_laws():
        if law and law not in into.law_names:
            into.law_names.append(law)
    if other.flag_for_review and not into.flag_for_review:
        into.flag_for_review = True
        if other.notes and other.notes not in into.notes:
            into.notes = f"{into.notes}; {other.notes}".strip("; ")


def _norm_excerpt(text: str) -> str:
    """Whitespace-collapsed excerpt, for containment comparison / de-duplication."""
    return " ".join(text.split())


def _norm_law(name: str) -> str:
    """Whitespace-collapsed, lower-cased law name — the LAW-IDENTITY key for merging."""
    return " ".join((name or "").split()).lower()


def _stronger(incumbent: OutputRow, challenger: OutputRow) -> tuple[OutputRow, OutputRow]:
    """(keeper, dropped) for two near-duplicate citations of the same provision.

    Higher calibrated confidence wins; ties break to the more complete quote; a full
    tie keeps the ``incumbent`` (deterministic + stable output order)."""
    ci, cc = (incumbent.confidence or 0.0), (challenger.confidence or 0.0)
    if cc > ci:
        return challenger, incumbent
    if cc < ci:
        return incumbent, challenger
    if len(_norm_excerpt(challenger.verbatim_snippet)) > len(
        _norm_excerpt(incumbent.verbatim_snippet)
    ):
        return challenger, incumbent
    return incumbent, challenger


def _select_export_rows(candidates: list[OutputRow], trace: object) -> list[OutputRow]:
    """Filter the mapped rows down to the strongest DISTINCT evidence per indicator.

    Precision over recall (the RDTII goal): an absence indicator otherwise attracts
    the whole Act. Two deterministic, fully-logged stages — neither of which can drop
    a distinct substantive provision:

    1. Drop citations that are not substantive evidence: non-operative boilerplate
       (short/long title, reprint header, Part/Schedule heading, bare running header)
       and OUT-OF-SCOPE rows (relevance below the scorer's own in-scope threshold —
       the score already ignores these; exporting them was the leak).
    2. Consolidate near-duplicate citations of the SAME provision to the strongest,
       folding the dropped copy's laws/URLs in. IDENTICAL verbatim text merges across
       instruments/laws (an Act + its subsidiary Regulation both contain the exact
       quote); a CONTAINMENT match (texts differ) merges ONLY within the same law, so
       two DIFFERENT laws that share an indicator+section label but quote different
       text stay DISTINCT — nothing is dropped or misattributed. Distinct provisions
       and distinct sub-provisions are all preserved.
    """

    def dropped(row: OutputRow, reason: str) -> None:
        # Never silently truncate — the audit trail records every dropped citation.
        trace.event(
            "export.provision_dropped",
            reason=reason,
            indicator=row.indicator_id,
            article=row.article_section,
            excerpt=row.verbatim_snippet[:160],
            confidence=row.confidence,
            relevance=row.relevance,
        )

    admitted: list[OutputRow] = []
    for row in candidates:
        if row.relevance is not None and row.relevance < IN_SCOPE_THRESHOLD:
            dropped(row, "out_of_scope_relevance")
            continue
        reason = non_operative_reason(row.verbatim_snippet)
        if reason:
            dropped(row, reason)
            continue
        admitted.append(row)

    reps: dict[tuple[str, str], list[OutputRow]] = {}
    order: list[tuple[str, str]] = []
    for row in admitted:
        key = (row.indicator_id, row.article_section)
        bucket = reps.get(key)
        if bucket is None:
            reps[key] = [row]
            order.append(key)
            continue
        norm = _norm_excerpt(row.verbatim_snippet)
        row_law = _norm_law(row.law_name)
        dup_index: int | None = None
        for i, rep in enumerate(bucket):
            rep_norm = _norm_excerpt(rep.verbatim_snippet)
            # IDENTICAL verbatim text merges across ANY instrument/law — both genuinely
            # contain the exact quote (an Act + its subsidiary Regulation, a landing
            # page + its PDF), so listing every law/URL is safe and intended.
            if norm == rep_norm:
                dup_index = i
                break
            # CONTAINMENT (one quote a strict substring of the other, texts DIFFER)
            # merges ONLY within the SAME law. Across DIFFERENT laws it would attribute
            # the surviving quote to a law that does not contain it and drop the other's
            # distinct quote — so different laws with differing text stay DISTINCT rows.
            if (norm in rep_norm or rep_norm in norm) and _norm_law(rep.law_name) == row_law:
                dup_index = i
                break
        if dup_index is None:
            bucket.append(row)
            continue
        keep, drop = _stronger(bucket[dup_index], row)
        if keep is row:  # the challenger is the stronger citation — take its slot
            bucket[dup_index] = row
        _merge_sources(keep, drop)
        dropped(drop, "near_duplicate_provision")

    return [row for key in order for row in reps[key]]


def _score_pillar(
    container: Container,
    country: str,
    pillar: Pillar,
    verified: list[VerifiedMapping],
    result: PipelineResult,
    include_third_party: bool,
) -> None:
    """Zone-3 (optional): score every indicator of the pillar, weight-aggregate
    into a pillar score, and stamp each row with its indicator's score.

    Regulatory indicators are scored from their accepted, in-scope evidence.
    Third-party indicators (e.g. 6.5, sourced from TAPED not statutes) are scored
    and CITED from the curated binding-commitments reference set — so the pillar
    aggregate is complete instead of silently dropping 6.5's weight."""
    specs = container.registry.regulatory_for_pillar(pillar)
    evidence: dict[str, list[Evidence]] = {s.code: [] for s in specs}
    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        m = vm.mapping
        # Out-of-scope clauses (low relevance, e.g. a government-data carve-out)
        # are flagged for review but excluded from the score.
        if (m.relevance or 0.0) < IN_SCOPE_THRESHOLD:
            continue
        if m.indicator_code in evidence:
            evidence[m.indicator_code].append(
                Evidence(
                    text=m.source_span.verbatim_excerpt,
                    coverage=m.coverage,
                    data_type=m.data_type,
                )
            )
    indicator_scores = [score_indicator(s, evidence[s.code]) for s in specs]

    # Third-party indicators (TAPED-sourced, e.g. P6-I5): score + emit cited rows.
    # Only on a full discovery run — the raw-text path maps a single pasted clause
    # and must not append an unrelated treaty row.
    if include_third_party:
        for spec in container.registry.for_pillar(pillar):
            if spec.is_regulatory:
                continue
            cset = load_commitments(country)
            if cset is not None and cset.indicator != spec.code:
                cset = None
            indicator_scores.append(score_commitments(spec, cset))
            if cset is not None:
                result.rows.extend(commitment_rows(country, spec, cset))

    result.pillar_score = score_pillar(int(pillar), indicator_scores)
    score_by_code = {s.code: s.score for s in indicator_scores}
    for row in result.rows:
        if row.indicator_id in score_by_code:
            row.rdtii_score = score_by_code[row.indicator_id]


def run_pipeline(container: Container, country: str, pillar: Pillar) -> PipelineResult:
    started = time.perf_counter()
    result = PipelineResult(
        country=country.upper(),
        pillar=pillar,
        taxonomy_profile=container.registry.profile,
    )

    try:
        return _run(container, country, pillar, result, started)
    finally:
        # Release a reused live browser (PlaywrightCrawler) so a run never orphans
        # a Chromium/driver process; no-op for the offline fixture crawler.
        getattr(container.crawler, "close", lambda: None)()


def run_pipeline_text(
    container: Container, country: str, pillar: Pillar, text: str
) -> PipelineResult:
    """Map a pasted provision directly (Zone-2), skipping discovery (issue #50).

    The supplied text is routed through the same extractor + chunker as a fetched
    document, then mapped/verified/scored exactly like a discovered source — so a
    judge can paste a clause and watch ARDEA cite + score it with no crawl."""
    started = time.perf_counter()
    result = PipelineResult(
        country=country.upper(),
        pillar=pillar,
        taxonomy_profile=container.registry.profile,
    )
    try:
        raw = RawContent(url="user://provision", content_type="text/plain", text=text)
        document = container.extractor.extract(raw, country.upper())
        # Map ONLY the pasted clause: no discovery, and no third-party (treaty) rows
        # appended — every exported row must cite the pasted text.
        return _map_and_assemble(
            container, country, pillar, [document], result, started, include_third_party=False
        )
    finally:
        getattr(container.crawler, "close", lambda: None)()


def _run(
    container: Container,
    country: str,
    pillar: Pillar,
    result: PipelineResult,
    started: float,
) -> PipelineResult:
    discovered = DiscoveryAgent(container).run(country, pillar)
    result.sources = discovered.sources
    return _map_and_assemble(container, country, pillar, discovered.documents, result, started)


def _map_and_assemble(
    container: Container,
    country: str,
    pillar: Pillar,
    documents: list[Document],
    result: PipelineResult,
    started: float,
    include_third_party: bool = True,
) -> PipelineResult:
    """Shared tail of every run: ingest documents -> map -> verify -> rows -> score
    -> cost. Used by both the discovery path (_run) and the raw-text path.

    ``include_third_party`` emits the TAPED-sourced indicator rows (e.g. 6.5); the
    raw-text path disables it so only the pasted clause is cited."""
    for document in documents:
        container.store.save_document(document)
        container.store.save_chunks(container.extractor.chunk(document))
    docs_by_id = {d.id: d for d in documents}

    known = load_known_provisions(country)
    verified, usage = map_documents(container, country, pillar, documents, known)
    result.verified = verified

    candidates: list[OutputRow] = []
    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        source_doc = docs_by_id.get(vm.document_id)
        if source_doc is None:
            continue
        row = _row(vm, source_doc)
        # Reuse the official source URL the Round 1 DB recorded for this law (when
        # the inventory is present), so a rediscovered law cites its canonical URL.
        # NB: the known-provisions registry is keyed by ECONOMY CODE, so these
        # lookups must use source_doc.country — row.economy is now the UN name.
        for official in known.urls_for(source_doc.country, row.law_name):
            if official not in row.source_urls:
                row.source_urls.append(official)
        # Backfill the otherwise-blank Law Number / Last Amended: from the Round-1
        # inventory first, else parse a statute number from the title.
        meta = known.meta_for(source_doc.country, row.law_name)
        if not row.law_number:
            row.law_number = meta.get("law_number") or parse_law_number(row.law_name)
        if not row.last_amended:
            row.last_amended = meta.get("last_amended", "")
        candidates.append(row)

    # Export precision (over-mapping defect): drop non-substantive boilerplate and
    # out-of-scope citations, then consolidate near-duplicate citations of the SAME
    # provision — every distinct substantive provision survives, every drop is traced.
    result.rows.extend(_select_export_rows(candidates, container.trace))

    _score_pillar(container, country, pillar, verified, result, include_third_party)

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
