"""Core domain models.

These types flow through the whole pipeline and are the contract every adapter
and node speaks. They are deliberately free of any I/O or third-party-library
concern. Pydantic gives validation + cheap (de)serialisation for the JSON export
and the Audit-UI API.
"""

from __future__ import annotations

import bisect
import re
from datetime import UTC, datetime
from enum import IntEnum, StrEnum

from pydantic import BaseModel, ConfigDict, Field


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Pillar(IntEnum):
    """RDTII pillars in scope for Round 1."""

    CROSS_BORDER = 6
    DOMESTIC = 7


class DocumentType(StrEnum):
    HTML = "html"
    PDF_NATIVE = "pdf_native"
    PDF_SCANNED = "pdf_scanned"
    DOCX = "docx"
    TEXT = "text"


class AuthorityStatus(StrEnum):
    AUTHORITATIVE = "authoritative"
    QUARANTINED = "quarantined"


class Binding(StrEnum):
    """How a source should be treated for citation purposes."""

    BINDING = "binding"  # primary law — citable as authority
    GUIDANCE = "guidance"  # non-binding (e.g. ministry guideline) — context only
    UNKNOWN = "unknown"


class ReviewStatus(StrEnum):
    """Where a mapping is routed after verification."""

    AUTO_ACCEPT = "auto_accept"
    REVIEW = "review"
    CONFLICT = "conflict"
    REJECTED = "rejected"  # failed verbatim verification — never exported


class DiscoveryTag(StrEnum):
    NEW = "NEW"  # found independently, beyond the sample kit
    KNOWN = "KNOWN"  # present in the sample-kit examples


class Coverage(StrEnum):
    """RDTII coverage of a measure — load-bearing for scoring (horizontal usually
    scores higher than sectoral). 'Horizontal' = cross-sectoral / cross-cutting."""

    HORIZONTAL = "horizontal"
    SECTORAL = "sectoral"
    UNKNOWN = "unknown"


class DataType(StrEnum):
    """Whether a measure targets personal data (scores higher under RDTII) or
    non-personal / a specific data set."""

    PERSONAL = "personal"
    NON_PERSONAL = "non_personal"
    UNKNOWN = "unknown"


class EconomyScope(StrEnum):
    """How many destination economies a transfer measure targets — the 6.1 rubric's
    third axis: a ban aimed at a SINGLE named economy caps at 0.5, a general /
    multi-economy ban can score 1."""

    MULTIPLE = "multiple"
    SINGLE = "single"
    UNKNOWN = "unknown"


# ----------------------------------------------------------------------------
# Discovery (L1)
# ----------------------------------------------------------------------------
class DiscoveredSource(BaseModel):
    """A URL surfaced by discovery, after the authority gate has judged it."""

    url: str
    domain: str
    country: str
    authority_status: AuthorityStatus
    binding: Binding = Binding.UNKNOWN
    kind: str = "unknown"  # legislation_portal | data_protection_authority | ...
    discovered_via: str = "seed"  # seed | searxng | reference_chase
    quarantine_reason: str | None = None
    found_at: datetime = Field(default_factory=_utcnow)


# ----------------------------------------------------------------------------
# Extraction (L2)
# ----------------------------------------------------------------------------
class Document(BaseModel):
    """A retrieved, type-routed legal document with normalised full text."""

    id: str
    country: str
    source_url: str
    doc_type: DocumentType
    title: str = ""
    law_number: str | None = None
    last_amended: str | None = None
    binding: Binding = Binding.UNKNOWN
    text: str  # canonical full text used for citation char offsets
    page_count: int | None = None
    ocr_cer: float | None = None  # OCR character error rate, when applicable
    source_path: str | None = None  # local file the document was read from, when applicable
    language: str = "en"
    discovered_via: str = "seed"  # seed | searxng | crawl | reference_chase
    served_via: str | None = None  # fixture | http | browser | bundled_fallback (fetch provenance)
    retrieved_at: datetime = Field(default_factory=_utcnow)
    # HTML deep-link map: section number ("26", "16C") -> the id of the element
    # that introduces it, so an HTML citation resolves to "path#id" (issue #18).
    # Empty for non-HTML sources, which locate by page number instead.
    anchors: dict[str, str] = Field(default_factory=dict)
    # Multi-page PDFs: the char offset in `text` where each page starts (page i is
    # page_offsets[i-1]), so a citation's char offset maps to its true page number
    # for pinpoint locators ("page 14"). None for HTML / single-blob sources.
    page_offsets: list[int] | None = None

    def page_for_offset(self, char_start: int) -> int | None:
        """1-based page containing ``char_start`` in ``text``; None if unmapped.

        Clamped to >= 1 so a non-positive offset still resolves to the first page."""
        if not self.page_offsets:
            return None
        return max(1, bisect.bisect_right(self.page_offsets, char_start))


class Chunk(BaseModel):
    """An article/section-boundary chunk carrying its location in the source."""

    id: str
    document_id: str
    article_ref: str  # e.g. "Section 26(2)" / "Art. 13(1)(a)"
    hierarchy: str = ""  # e.g. "Part III > Division 3 > Section 26"
    text: str
    char_start: int  # offset into Document.text
    char_end: int
    page: int | None = None
    embedding: list[float] | None = None


# ----------------------------------------------------------------------------
# Mapping (L4)
# ----------------------------------------------------------------------------
class SourceSpan(BaseModel):
    """The verbatim citation anchor — the heart of anti-hallucination."""

    article_ref: str
    char_start: int
    char_end: int
    verbatim_excerpt: str
    page: int | None = None


class ProvisionMapping(BaseModel):
    """Structured LLM output (schema-constrained). Pre-verification."""

    indicator_code: str  # e.g. "P6-I1"
    source_span: SourceSpan
    mapping_rationale: str = Field(default="", max_length=300)
    conflict_detected: bool = False
    reasoning_trace: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    # The model's RAW self-reported confidence, kept for the technical judge.
    # `confidence` above is the CALIBRATED value (issue #36); this preserves the
    # uncalibrated self-report so the two can be compared. None pre-calibration.
    self_reported_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    # RDTII scoping signals (issue: scope-aware mapping). Coverage + data_type
    # drive the indicator score; relevance is in-scope confidence, kept SEPARATE
    # from extraction `confidence` per the methodology.
    coverage: Coverage = Coverage.UNKNOWN
    sector: str = ""  # named sector when coverage is sectoral
    data_type: DataType = DataType.UNKNOWN
    economy_scope: EconomyScope = EconomyScope.UNKNOWN  # 6.1 third axis (#Z2-09)
    relevance: float = Field(default=0.0, ge=0.0, le=1.0)


class VerifiedMapping(BaseModel):
    """A mapping after deterministic verification + classifier cross-check."""

    document_id: str
    mapping: ProvisionMapping
    status: ReviewStatus
    verbatim_ok: bool
    classifier_agrees: bool | None = None
    discovery_tag: DiscoveryTag = DiscoveryTag.NEW
    # Legal-ambiguity flag (#70): True only when a human should look for a
    # SUBSTANTIVE reason — a conflicting/disagreed mapping, an out-of-scope
    # carve-out, or a garbled OCR source — NOT merely because the calibrated
    # confidence sits below auto-accept. That routing signal is carried separately
    # (see OutputRow.needs_verification), so the flag stays meaningful and
    # selective rather than firing on every conservatively-scored row.
    flag_for_review: bool = False
    notes: str = ""
    # How the calibrated `mapping.confidence` was derived from the corroboration
    # signals (issue #36) — surfaced so "why is this 0.72?" is auditable.
    confidence_rationale: str = ""
    # Full model I/O for transparency (the front-end reveals these): the exact user
    # prompt the model received for this chunk (source text + candidate indicators)
    # and the raw structured response it returned.
    llm_prompt: str = ""
    llm_response: str = ""
    # Pass-1 ranking sub-scores for the indicator this mapping was drawn from
    # (semantics dominate keyword overlap, #45) — surfaced so the demo reveals WHY
    # this indicator was a candidate, not just that it matched.
    semantic_score: float | None = None
    keyword_score: float | None = None
    # Which model actually produced this mapping — the primary, or the open-weights
    # fallback if the primary errored (#37). Per-call provenance, not run-level.
    served_by: str = ""


# ----------------------------------------------------------------------------
# Zone-3 scoring (optional) — per-indicator RDTII score + weighted roll-up.
# ----------------------------------------------------------------------------
class IndicatorScore(BaseModel):
    """One indicator's RDTII score (0 / 0.25 / 0.5 / 1) from its accepted evidence."""

    code: str  # "P6-I1"
    rdtii_number: str = ""  # "6.1"
    score: float
    weight: float | None = None
    coverage: Coverage = Coverage.UNKNOWN
    rationale: str = ""
    evidence_count: int = 0


class PillarScore(BaseModel):
    """The weighted aggregate of a pillar's indicator scores (0-1)."""

    pillar: int
    score: float  # Σ(indicator_score · weight) normalised by Σ(weight)
    indicators: list[IndicatorScore] = Field(default_factory=list)


# ----------------------------------------------------------------------------
# Output (L5).
#
# OFFICIAL_COLUMNS mirrors OUTPUT_TEMPLATE_31MAY.xlsx EXACTLY (names + order) —
# this is the policy-judge submission CSV. OUTPUT_COLUMNS is ARDEA's richer
# "extended" view (adds Pillar / Coverage / Sector / Relevance / RDTII Score /
# Flag for Review / Needs Verification) for the technical judge; it ships as a
# second CSV + the JSON. Flag for Review is a SUBSTANTIVE / legal-ambiguity signal;
# Needs Verification is the below-auto-accept routing signal — kept distinct (#70).
# ----------------------------------------------------------------------------
OFFICIAL_COLUMNS: tuple[str, ...] = (
    "Economy",
    "Law Name",
    "Law Number / Ref",
    "Last Amended",
    "Indicator ID",
    "Article / Section",
    "Discovery Tag",
    "Location Reference",
    "Verbatim Snippet",
    "Mapping Rationale",
    "Source URL",
    "Confidence",
    "Notes",
)

OUTPUT_COLUMNS: tuple[str, ...] = (
    "Economy",
    "Law Name",
    "Law Number / Ref",
    "Last Amended",
    "Pillar",
    "Indicator ID",
    "Coverage",
    "Sector",
    "Article / Section",
    "Discovery Tag",
    "Location Reference",
    "Verbatim Snippet",
    "Mapping Rationale",
    "Source URL",
    "Confidence",
    "Relevance",
    "RDTII Score",
    "Flag for Review",
    "Needs Verification",
    "Notes",
)


def _fmt(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


_YEAR_RE = re.compile(r"\b(1[89]\d{2}|2\d{3})\b")


def _official_year(last_amended: str) -> str:
    """The template asks for the *year* of the most recent amendment, so the
    official cell collapses any richer value ("February 2021", "2018-12-30") to
    its year; the full string stays in the extended CSV + JSON. Text without a
    recognisable CE year passes through unchanged."""
    match = _YEAR_RE.search(last_amended)
    return match.group(1) if match else last_amended


class OutputRow(BaseModel):
    """One provision -> indicator mapping, in the official submission schema.

    Mirrors the RDTII output template: it carries Pillar, Coverage
    (horizontal/sectoral) + sector, Relevance (in-scope) kept distinct from
    extraction Confidence, the optional Zone-3 RDTII score (0 / 0.25 / 0.5 / 1), an explicit
    Flag-for-review, and supports a provision cited from MULTIPLE laws/URLs
    (e.g. an Act plus its subsidiary Regulation) via ``source_urls``/``law_names``.
    """

    economy: str
    law_name: str
    law_number: str = ""
    last_amended: str = ""
    pillar: int = 0
    indicator_id: str
    coverage: Coverage = Coverage.UNKNOWN
    sector: str = ""
    article_section: str
    discovery_tag: DiscoveryTag
    location_reference: str = ""
    verbatim_snippet: str
    mapping_rationale: str = ""
    source_url: str  # primary citing URL (first of source_urls)
    confidence: float | None = None  # extraction certainty (how sure the quote/map is)
    relevance: float | None = None  # in-RDTII-scope relevance, SEPARATE from confidence
    rdtii_score: float | None = None  # optional Zone-3 indicator score (0 / 0.25 / 0.5 / 1)
    # Flag for Review (#70): a SUBSTANTIVE / legal-ambiguity signal — set only for a
    # conflicting or disagreed mapping, an out-of-scope carve-out, or a garbled OCR
    # source. NOT set merely because confidence is below auto-accept.
    flag_for_review: bool = False
    # needs_verification (#70): the routing signal — True when the row was NOT
    # auto-accepted (calibrated confidence below AUTO_ACCEPT, or any review trigger),
    # so the technical judge still sees ARDEA's precision-first conservatism. Kept
    # SEPARATE from flag_for_review and out of the official CSV (extended + JSON only).
    needs_verification: bool = False
    # Multi-law / multi-URL: every instrument + URL that evidences this provision.
    # The scalar law_name/law_number/source_url stay the primary (first) entry.
    source_urls: list[str] = Field(default_factory=list)
    law_names: list[str] = Field(default_factory=list)
    # Multi-instrument statute numbers (#68): when a consolidated row cites an Act
    # AND its subsidiary Regulation, the official "Law Number / Ref" cell carries
    # every ref (" ; "-joined), matching the template's own multi-ref example
    # ("Act 709, B.E. 2562"). The scalar law_number stays the primary entry.
    law_numbers: list[str] = Field(default_factory=list)
    notes: str = ""
    # --- technical-judge metadata (issue #17): present in the JSON export, never
    # in the CSV (as_ordered emits only OUTPUT_COLUMNS). ---
    ocr_quality_cer: float | None = None  # source document's CER, if it was OCR'd
    source_pdf_path: str | None = None  # local path to the retrieved PDF, when applicable
    raw_context: str = ""  # source text window the mapping was drawn from (hallucination check)
    reasoning_trace: str = ""  # model's mapping rationale trace, when provided
    semantic_score: float | None = None  # Pass-1 cosine similarity for the mapped indicator
    keyword_score: float | None = None  # Pass-1 keyword-overlap fraction
    served_by: str = ""  # model that produced this mapping (primary or open-weights fallback)
    # Calibrated-confidence transparency (issue #36): the model's raw self-report
    # (vs. the calibrated `confidence`) and the per-signal derivation of the latter.
    self_reported_confidence: float | None = None
    confidence_rationale: str = ""

    def all_urls(self) -> list[str]:
        return self.source_urls or ([self.source_url] if self.source_url else [])

    def all_laws(self) -> list[str]:
        return self.law_names or ([self.law_name] if self.law_name else [])

    def all_law_numbers(self) -> list[str]:
        return self.law_numbers or ([self.law_number] if self.law_number else [])

    def as_official_row(self) -> list[str]:
        """Cell values in the EXACT official-template order (OFFICIAL_COLUMNS) —
        the policy-judge submission CSV. Extra ARDEA fields go to the extended CSV
        + JSON, not here.

        Template-fidelity rules the official cells must honour: the Economy cell
        carries the official UN name (not the ISO code); the Source URL cell holds a
        single direct URL (any additional instruments' URLs move into Notes so the
        one-URL contract holds); the full multi-URL list stays in the extended CSV."""
        from ardea.domain.countries import official_name

        urls = self.all_urls()
        primary_url = urls[0] if urls else ""
        extra_urls = urls[1:]
        notes = self.notes
        if extra_urls:
            addl = "additional sources: " + " ; ".join(extra_urls)
            notes = f"{notes}; {addl}".strip("; ") if notes else addl
        return [
            official_name(self.economy),
            " ; ".join(self.all_laws()),
            " ; ".join(self.all_law_numbers()),
            _official_year(self.last_amended),
            self.indicator_id,
            self.article_section,
            self.discovery_tag.value,
            self.location_reference,
            self.verbatim_snippet,
            self.mapping_rationale,
            primary_url,
            _fmt(self.confidence),
            notes,
        ]

    def as_ordered(self) -> list[str]:
        """Return cell values in the exact OUTPUT_COLUMNS order (extended view)."""
        return [
            self.economy,
            " ; ".join(self.all_laws()),
            " ; ".join(self.all_law_numbers()),
            self.last_amended,
            str(self.pillar) if self.pillar else "",
            self.indicator_id,
            self.coverage.value,
            self.sector,
            self.article_section,
            self.discovery_tag.value,
            self.location_reference,
            self.verbatim_snippet,
            self.mapping_rationale,
            "\n".join(self.all_urls()),
            _fmt(self.confidence),
            _fmt(self.relevance),
            _fmt(self.rdtii_score),
            "Yes" if self.flag_for_review else "No",
            "Yes" if self.needs_verification else "No",
            self.notes,
        ]


# ----------------------------------------------------------------------------
# Run-level result (what the CLI / export / API consume)
# ----------------------------------------------------------------------------
class CostEstimate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0
    documents: int = 0
    seconds: float = 0.0


class BaselineDiscrepancy(BaseModel):
    """One error-checking finding against the organisers' Round-1 legal-inventory
    baseline (the "error-checking" half of the 20-pt Malaysia task).

    A discrepancy names a baseline citation that a reviewer should correct — e.g. an
    anchor statute cited on a non-government mirror (a university copy, a law-firm
    blog, an NGO archive) rather than the official gazette/portal."""

    economy: str
    law: str
    issue: str  # "non_official_source" | "missing_source_url"
    baseline_url: str = ""
    baseline_host: str = ""
    detail: str = ""
    suggested_official_source: str = ""


class PipelineResult(BaseModel):
    country: str
    pillar: Pillar
    taxonomy_profile: str
    rows: list[OutputRow] = Field(default_factory=list)
    sources: list[DiscoveredSource] = Field(default_factory=list)
    verified: list[VerifiedMapping] = Field(default_factory=list)
    pillar_score: PillarScore | None = None  # optional Zone-3 weighted score
    baseline_discrepancies: list[BaselineDiscrepancy] = Field(default_factory=list)
    cost: CostEstimate = Field(default_factory=CostEstimate)
    started_at: datetime = Field(default_factory=_utcnow)
    finished_at: datetime | None = None

    @property
    def new_evidence_count(self) -> int:
        return sum(1 for r in self.rows if r.discovery_tag is DiscoveryTag.NEW)
