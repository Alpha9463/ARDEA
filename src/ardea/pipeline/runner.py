"""Pipeline runner — wires the nodes and assembles a PipelineResult."""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse

from ardea.config import (
    find_repo_root,
    load_authorities,
    load_commitments,
    load_general_laws,
    load_known_provisions,
    load_round1_inventory,
)
from ardea.container import Container
from ardea.domain.absence import absence_row
from ardea.domain.commitments import commitment_rows, no_commitment_row, score_commitments
from ardea.domain.discovery import parse_law_number
from ardea.domain.discrepancy import check_baseline_sources
from ardea.domain.models import (
    BaselineDiscrepancy,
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
from ardea.domain.relevance import IN_SCOPE_THRESHOLD
from ardea.domain.scoring import Evidence, score_indicator, score_pillar
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.pipeline.nodes import map_documents
from ardea.ports import RawContent

_PDF_TYPES = (DocumentType.PDF_NATIVE, DocumentType.PDF_SCANNED)
_CONTEXT_PAD = 160  # chars of source text on each side of the cited span (raw_context)
_SECTION_NUM_RE = re.compile(r"(\d{1,3}[A-Z]?)")
_PILLAR_RE = re.compile(r"P(\d+)")
# Statuses that were not auto-accepted -> OutputRow.needs_verification (the
# precision-first routing signal, distinct from the legal-ambiguity flag_for_review).
_NEEDS_VERIFICATION_STATUSES = (ReviewStatus.REVIEW, ReviewStatus.CONFLICT)


def _repo_relative(path: str | None) -> str | None:
    """A source path under the repo is recorded repo-relative, so committed
    exports carry machine-independent paths (no local username, no churn when
    the package is regenerated from a different checkout)."""
    if not path:
        return path
    try:
        return str(Path(path).resolve().relative_to(find_repo_root()))
    except ValueError:
        return path


def _status_note(vm: VerifiedMapping) -> str | None:
    """A human-readable routing note. A REVIEW row is distinguished by WHY: a
    substantive/legal-ambiguity flag reads as 'queued_for_review', whereas a row
    that is merely below auto-accept confidence reads as conservatism, not doubt."""
    if vm.status is ReviewStatus.CONFLICT:
        return "conflict_needs_legal_review"
    if vm.status is ReviewStatus.REVIEW:
        return "queued_for_review" if vm.flag_for_review else "below_auto_accept_confidence"
    return None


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
    status_note = _status_note(vm)
    if status_note:
        notes.append(status_note)
    if vm.notes:
        notes.append(vm.notes)
    # raw_context: the source-text window the mapping was drawn from, so the
    # technical judge can confirm the verbatim snippet against its surroundings.
    raw_context = document.text[
        max(0, span.char_start - _CONTEXT_PAD) : span.char_end + _CONTEXT_PAD
    ].strip()
    m = vm.mapping
    return OutputRow(
        economy=document.country,
        law_name=document.title,
        law_number=document.law_number or "",
        last_amended=document.last_amended or "",
        pillar=_pillar_of(m.indicator_code),
        indicator_id=m.indicator_code,
        coverage=m.coverage,
        sector=m.sector,
        article_section=span.article_ref,
        discovery_tag=vm.discovery_tag,
        location_reference=_location_reference(document, span),
        verbatim_snippet=span.verbatim_excerpt,
        mapping_rationale=m.mapping_rationale,
        source_url=document.source_url,
        confidence=m.confidence,
        relevance=m.relevance,
        flag_for_review=vm.flag_for_review,
        needs_verification=vm.status in _NEEDS_VERIFICATION_STATUSES,
        source_urls=[document.source_url],
        law_names=[document.title] if document.title else [],
        law_numbers=[document.law_number] if document.law_number else [],
        notes="; ".join(notes),
        ocr_quality_cer=document.ocr_cer,
        source_pdf_path=_repo_relative(document.source_path)
        if document.doc_type in _PDF_TYPES
        else None,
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
    was flagged (e.g. a scanned twin downgraded to review) or needed verification,
    the merged row inherits that signal and keeps the flagged twin's note."""
    for url in other.all_urls():
        if url and url not in into.source_urls:
            into.source_urls.append(url)
    for law in other.all_laws():
        if law and law not in into.law_names:
            into.law_names.append(law)
    if not into.law_numbers and into.law_number:
        into.law_numbers = [into.law_number]
    for num in other.all_law_numbers():
        if num and num not in into.law_numbers:
            into.law_numbers.append(num)
    into.needs_verification = into.needs_verification or other.needs_verification
    into.flag_for_review = into.flag_for_review or other.flag_for_review
    # Carry the twin's explanation with WHICHEVER review signal it introduced, so an
    # inherited flag OR needs_verification never surfaces on the merged row without
    # its reason (e.g. a below-auto-accept twin's 'below_auto_accept_confidence').
    if (
        (other.flag_for_review or other.needs_verification)
        and other.notes
        and other.notes not in into.notes
    ):
        into.notes = f"{into.notes}; {other.notes}".strip("; ")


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
                    economy_scope=m.economy_scope,
                )
            )
    indicator_scores = [score_indicator(s, evidence[s.code]) for s in specs]

    # Absence rows (#49): an indicator with NO accepted evidence still appears in
    # the export, citing the economy's general framework law with the score
    # rationale — the methodology wants a cited score-carrying row, not an omitted
    # one. Full discovery runs only (same rationale as the third-party guard
    # below): a single pasted clause must not fan out into unrelated absence rows.
    #
    # Gate on EXPORTED rows, not just in-scope `evidence`: an out-of-scope carve-out
    # hit (government-data / enabling-power) is kept as a flagged REVIEW row — it is
    # exported but excluded from `evidence` (relevance < IN_SCOPE_THRESHOLD). An
    # indicator that already has ANY exported row must NOT also get a contradictory
    # "no qualifying measure found" absence row (would be a self-inconsistent CSV).
    if include_third_party:
        general_law = load_general_laws(country).get(int(pillar))
        if general_law:
            by_code = {s.code: s for s in indicator_scores}
            exported = {r.indicator_id for r in result.rows}
            for spec in specs:
                if not evidence[spec.code] and spec.code not in exported:
                    result.rows.append(absence_row(country, spec, by_code[spec.code], general_law))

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
            tp_score = score_commitments(spec, cset)
            indicator_scores.append(tp_score)
            if cset is not None and cset.commitments:
                result.rows.extend(commitment_rows(country, spec, cset))
            else:
                # No recorded agreement (non-RCEP/CPTPP economy): still emit a cited
                # score-carrying row so the Provisions table + CSV match the scored
                # indicators shown on the Score tab (#UI-p6i5).
                result.rows.append(no_commitment_row(country, spec, tp_score))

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
        # a Chromium/driver process; no-op for the offline fixture crawler. Same for
        # the LLM's connection pool (#56): a per-request container in a long-lived
        # server must not accumulate httpx pools; no-op for stub/SDK-managed adapters.
        getattr(container.crawler, "close", lambda: None)()
        getattr(container.llm, "close", lambda: None)()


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
            container,
            country,
            pillar,
            [document],
            result,
            started,
            include_third_party=False,
            admit_all_candidates=True,
        )
    finally:
        getattr(container.crawler, "close", lambda: None)()
        getattr(container.llm, "close", lambda: None)()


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
    admit_all_candidates: bool = False,
) -> PipelineResult:
    """Shared tail of every run: ingest documents -> map -> verify -> rows -> score
    -> cost. Used by both the discovery path (_run) and the raw-text path.

    ``include_third_party`` emits the TAPED-sourced indicator rows (e.g. 6.5); the
    raw-text path disables it so only the pasted clause is cited.
    ``admit_all_candidates`` (raw-text path) lets the mapper judge a pasted clause
    even when Pass-1 admits no indicator candidate for it."""
    for document in documents:
        container.store.save_document(document)
        container.store.save_chunks(container.extractor.chunk(document))
    docs_by_id = {d.id: d for d in documents}

    known = load_known_provisions(country)
    verified, usage = map_documents(
        container, country, pillar, documents, known, admit_all=admit_all_candidates
    )
    result.verified = verified

    by_key: dict[tuple[str, str, str], OutputRow] = {}
    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        source_doc = docs_by_id.get(vm.document_id)
        if source_doc is None:
            continue
        row = _row(vm, source_doc)
        # Reuse the official source URL the Round 1 DB recorded for this law (when
        # the inventory is present), so a rediscovered law cites its canonical URL.
        for official in known.urls_for(row.economy, row.law_name):
            if official not in row.source_urls:
                row.source_urls.append(official)
        # Backfill the otherwise-blank Law Number / Last Amended: from the Round-1
        # inventory first, else parse a statute number from the title.
        meta = known.meta_for(row.economy, row.law_name)
        if not row.law_number:
            row.law_number = meta.get("law_number") or parse_law_number(row.law_name)
        if not row.last_amended:
            row.last_amended = meta.get("last_amended", "")
        # Consolidate: the SAME provision (indicator + section + verbatim text)
        # cited from different instruments/URLs — e.g. an Act and its subsidiary
        # Regulation, or a landing page and its PDF view — becomes ONE row that
        # lists every law + URL (the RDTII template allows multi-law/multi-URL).
        key = (row.indicator_id, row.article_section, " ".join(row.verbatim_snippet.split()))
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = row
            result.rows.append(row)
        else:
            _merge_sources(existing, row)

    _score_pillar(container, country, pillar, verified, result, include_third_party)

    # A pillar score is only meaningful if the engine actually LOOKED at something.
    # Zero documents AND zero judged sources means discovery had nothing to examine
    # (e.g. a mis/half-configured economy with no seeds) — scoring "found nothing"
    # there would fabricate a plausible-looking number from pure absence defaults
    # (the old hollow-economy 0.62 artifact). Genuine absence scoring stays intact:
    # any judged source or ingested document (including the raw-text path) keeps
    # the score.
    if not documents and not result.sources:
        result.pillar_score = None

    result.baseline_discrepancies = _baseline_discrepancies(container, country)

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


def _official_portal(country: str) -> str:
    """The economy's official legislation portal (first binding legislation_portal
    seed) — surfaced as the fix for a baseline citing a non-official mirror."""
    entry = load_authorities().get("countries", {}).get(country.upper(), {})
    for seed in entry.get("seeds", []):
        if seed.get("kind") == "legislation_portal" and seed.get("binding"):
            return str(seed.get("url", ""))
    return ""


def _baseline_discrepancies(container: Container, country: str) -> list[BaselineDiscrepancy]:
    """Error-check the organisers' Round-1 legal-inventory baseline for this economy
    (empty when the untracked Database/ inventory is absent, e.g. a bare clone)."""
    inventory = load_round1_inventory(country)
    if not inventory:
        return []
    return check_baseline_sources(
        country,
        inventory,
        container.authority.judge,
        suggested_official_source=_official_portal(country),
    )
