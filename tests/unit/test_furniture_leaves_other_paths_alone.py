"""The furniture stripper must be invisible to every path that is not a native
multi-page PDF.

Stripping runs inside `_pdf_to_text`'s native branch only. These tests pin the
blast radius end-to-end through the real RoutingExtractor: a single-page PDF, a
scanned PDF (OCR, which yields one blob with no page structure at all), and HTML
must all come out exactly as they did before this feature existed.
"""

from __future__ import annotations

import pytest

from ardea.domain.models import DocumentType

_FURNITURE = "Informal Consolidation - version in force from 5/12/2025"


def _pdf(pages: list[list[str]]) -> bytes:
    """A native PDF with a real text layer, one insert_text per line."""
    fitz = pytest.importorskip("fitz")  # PyMuPDF (extra: extract)
    pdf = fitz.open()
    for lines in pages:
        page = pdf.new_page()
        for i, line in enumerate(lines):
            page.insert_text((72, 72 + 14 * i), line)
    data: bytes = pdf.tobytes()
    pdf.close()
    return data


def _extract(data: bytes, ocr: object = None, url: str = "https://x/doc.pdf"):
    from ardea.adapters.extract import RoutingExtractor
    from ardea.ports import RawContent

    raw = RawContent(url=url, content_type="application/pdf", data=data)
    return RoutingExtractor(ocr=ocr).extract(raw, "SG")  # type: ignore[arg-type]


def test_single_page_pdf_is_untouched() -> None:
    """One page carries NO recurrence evidence — every line trivially appears on 100%
    of pages. Stripping would be a pure guess, so the page is passed through whole,
    furniture and all."""
    pytest.importorskip("fitz")
    doc = _extract(_pdf([["9. An organisation must obtain consent.", _FURNITURE]]))

    assert doc.doc_type is DocumentType.PDF_NATIVE
    assert doc.page_count == 1
    assert "An organisation must obtain consent." in doc.text
    assert _FURNITURE in doc.text  # untouched: the accepted false negative
    assert doc.page_offsets == [0]
    assert doc.page_for_offset(0) == 1


def test_scanned_pdf_ocr_path_is_untouched() -> None:
    """OCR returns one normalised blob with page boundaries already lost, so there is
    nothing for a per-page rule to act on. The stripper must never see it: page_offsets
    stays None and the OCR text reaches the Document verbatim."""
    pytest.importorskip("fitz")

    ocr_text = "\n".join([f"{_FURNITURE}\n5. Scanned provision {i}." for i in range(1, 13)])

    class _StubOcr:
        def __init__(self) -> None:
            self.calls = 0

        def ocr(self, data: bytes) -> tuple[str, float]:
            self.calls += 1
            return ocr_text, 0.01

    ocr = _StubOcr()
    # An (almost) empty text layer on every page is what routes to OCR.
    doc = _extract(_pdf([[] for _ in range(12)]), ocr=ocr)

    assert ocr.calls == 1
    assert doc.doc_type is DocumentType.PDF_SCANNED
    assert doc.page_offsets is None  # no page map -> the stripper never ran
    assert doc.ocr_cer == 0.01
    assert doc.text.count(_FURNITURE) == 12  # every copy survives, unstripped
    for i in range(1, 13):
        assert f"5. Scanned provision {i}." in doc.text


def test_html_path_is_untouched() -> None:
    """HTML has no pages. Trafilatura already does boilerplate removal; the furniture
    rule must not double up on it."""
    from ardea.adapters.extract import RoutingExtractor
    from ardea.ports import RawContent

    body = "".join(
        f"<p>{_FURNITURE}</p><p>{i}. An organisation must comply with the obligation.</p>"
        for i in range(1, 13)
    )
    html = f"<html><head><title>PDPA</title></head><body>{body}</body></html>"
    raw = RawContent(url="https://x/act.html", content_type="text/html", text=html)
    doc = RoutingExtractor(ocr=None).extract(raw, "SG")

    assert doc.doc_type is DocumentType.HTML
    assert doc.page_offsets is None  # no page map -> the stripper never ran
    assert doc.page_for_offset(0) is None
    assert doc.text.count(_FURNITURE) == 12  # every copy survives, unstripped
