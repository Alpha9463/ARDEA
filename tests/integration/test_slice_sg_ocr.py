"""Scanned-PDF (OCR) vertical slice.

The Singapore Statutes Online portal serves a Transfer Regulations "print copy"
as an image-only PDF (no text layer). The pipeline must route it to the OcrPort,
OCR the page, repair the scan artifacts, chunk the OCR'd text on section
boundaries, map a Pillar 6 provision, and cite it verbatim with page provenance,
all while the < 5% CER gate keeps poor scans out of auto-accept.

Requires the local OCR toolchain (tesseract + poppler) and the ``ocr`` extra;
skipped where either is absent (e.g. the offline CI profile).
"""

from __future__ import annotations

import shutil

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import DocumentType, Pillar, ReviewStatus
from ardea.pipeline import run_pipeline

_HAVE_BINARIES = bool(shutil.which("tesseract") and shutil.which("pdftoppm"))
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _HAVE_BINARIES, reason="tesseract/poppler not installed"),
]

_SCANNED_URL = "https://sso.agc.gov.sg/SL/PDPA-TransferRegs-2021.pdf"


def _require_ocr_extra() -> None:
    pytest.importorskip("pytesseract")
    pytest.importorskip("pdf2image")


def test_scanned_document_routes_to_ocr_and_is_clean() -> None:
    _require_ocr_extra()
    container = build_container(get_settings())
    raw = container.crawler.fetch(_SCANNED_URL)
    doc = container.extractor.extract(raw, "SG")

    assert doc.doc_type is DocumentType.PDF_SCANNED  # empty text layer -> OCR, not native
    assert doc.page_count == 1
    assert doc.ocr_cer is not None and doc.ocr_cer < 0.05  # demo asset is a clean scan
    # the OCR-repaired section marker chunks like clean text
    chunks = container.extractor.chunk(doc)
    assert any(c.article_ref.startswith("Section") for c in chunks)


def test_scanned_cer_is_true_edit_distance_vs_ground_truth() -> None:
    """The surfaced CER is a TRUE character-error-rate (edit distance vs the registered
    transcript), not the heuristic proxy — verified by reproducing it independently."""
    _require_ocr_extra()
    from ardea.adapters.ocr import compute_cer, ocr_reference

    container = build_container(get_settings())
    raw = container.crawler.fetch(_SCANNED_URL)
    doc = container.extractor.extract(raw, "SG")

    reference = ocr_reference(raw.source_path)
    assert reference is not None, "the SG demo scan must have a registered ground-truth transcript"
    ocr_text, _proxy = container.extractor._ocr.ocr(raw.data)  # same engine the extractor used
    assert doc.ocr_cer == compute_cer(ocr_text, reference)  # exact true CER, not the proxy
    assert doc.ocr_cer is not None and doc.ocr_cer < 0.05  # clean scan stays out of the gate


def test_scanned_pdf_flows_through_ocr_to_verbatim_citation() -> None:
    _require_ocr_extra()
    container = build_container(get_settings())
    result = run_pipeline(container, "SG", Pillar.CROSS_BORDER)

    # the image-only print copy was discovered off the portal (a crawl link)
    assert any(s.url == _SCANNED_URL for s in result.sources)

    scanned_rows = [r for r in result.rows if r.source_url == _SCANNED_URL]
    assert scanned_rows, "expected a provision mapped from the scanned PDF"
    row = scanned_rows[0]
    assert row.indicator_id.startswith("P6-")
    assert row.location_reference == "page 1"  # page provenance for the scan
    assert row.verbatim_snippet  # non-empty verbatim excerpt

    # anti-hallucination invariant holds even though this source text came from OCR
    vms = [
        v
        for v in result.verified
        if v.mapping.source_span and v.mapping.source_span.verbatim_excerpt == row.verbatim_snippet
    ]
    assert vms
    for vm in vms:
        if vm.status is not ReviewStatus.REJECTED:
            assert vm.verbatim_ok
