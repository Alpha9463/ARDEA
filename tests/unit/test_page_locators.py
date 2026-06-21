"""Pinpoint page locators: char-offset -> page mapping for multi-page PDFs (#46).

Single-page PDFs always located to page 1; multi-page native PDFs now record where
each page starts in the canonical text, so a citation's char offset resolves to its
true page ("page 14") instead of falling back to a pageless reference.
"""

from __future__ import annotations

import pytest

from ardea.domain.models import Document, DocumentType, SourceSpan
from ardea.pipeline.runner import _location_reference


def _doc(**kw: object) -> Document:
    base: dict[str, object] = {
        "id": "d",
        "country": "SG",
        "source_url": "https://x/multi.pdf",
        "doc_type": DocumentType.PDF_NATIVE,
    }
    base.update(kw)
    return Document(**base)  # type: ignore[arg-type]


def test_page_for_offset_maps_char_start_to_page() -> None:
    doc = _doc(text="A" * 100, page_offsets=[0, 40, 75])  # pages start at 0, 40, 75
    assert doc.page_for_offset(0) == 1
    assert doc.page_for_offset(39) == 1
    assert doc.page_for_offset(40) == 2  # exactly the page-2 boundary
    assert doc.page_for_offset(74) == 2
    assert doc.page_for_offset(75) == 3
    assert doc.page_for_offset(500) == 3  # past the end clamps to the last page


def test_page_for_offset_is_none_without_a_map() -> None:
    doc = _doc(doc_type=DocumentType.HTML, text="x", page_offsets=None)
    assert doc.page_for_offset(0) is None  # HTML locates by anchor, not page


def test_location_reference_reports_the_mapped_page() -> None:
    doc = _doc(text="x" * 200, page_offsets=[0, 40, 75])
    span = SourceSpan(
        article_ref="Section 99",
        char_start=80,
        char_end=120,
        verbatim_excerpt="overseas data transfer",
        page=doc.page_for_offset(80),
    )
    assert span.page == 3
    assert _location_reference(doc, span) == "page 3"


def test_native_multipage_pdf_records_page_offsets() -> None:
    fitz = pytest.importorskip("fitz")  # PyMuPDF (extra: extract)
    from ardea.adapters.extract import RoutingExtractor
    from ardea.ports import RawContent

    pdf = fitz.open()
    pdf.new_page().insert_text(
        (72, 72), "26.—(1) PAGE ONE — cross-border transfer of personal data outside the country."
    )
    pdf.new_page().insert_text(
        (72, 72), "99.—(1) PAGE TWO — overseas transfer of data to a place outside the country."
    )
    data = pdf.tobytes()
    pdf.close()

    raw = RawContent(url="https://x/multi.pdf", content_type="application/pdf", data=data)
    doc = RoutingExtractor(ocr=None).extract(raw, "SG")

    assert doc.doc_type is DocumentType.PDF_NATIVE  # real text layer -> not OCR
    assert doc.page_offsets is not None and len(doc.page_offsets) == 2
    # A citation on each page maps to the correct page number.
    assert doc.page_for_offset(doc.text.index("PAGE ONE")) == 1
    assert doc.page_for_offset(doc.text.index("PAGE TWO")) == 2
