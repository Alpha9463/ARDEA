"""OCR path: CER quality gate (pure) + scanned-PDF routing to the OcrPort.

A scanned/image PDF has an (almost) empty text layer, so RoutingExtractor must
route it through the OcrPort and surface the CER estimate for the < 5% review
gate (RDTII brief). The routing test needs PyMuPDF (extra: extract) to synthesize
an image-only PDF, so it skips where that is absent (e.g. the offline CI
profile); estimate_cer is a pure function and always runs.
"""

from __future__ import annotations

import pytest

from ardea.adapters.ocr import estimate_cer
from ardea.ports import RawContent


def test_estimate_cer_low_for_clean_text() -> None:
    assert estimate_cer("An organisation shall not transfer personal data") < 0.2


def test_estimate_cer_high_for_garble() -> None:
    # Vowel-less tokens are the OCR-garble signal the proxy keys on.
    assert estimate_cer("rn th nst shll nt trnsfr dt") > 0.5


def test_estimate_cer_empty_is_worst() -> None:
    assert estimate_cer("") == 1.0


class _StubOcr:
    """OcrPort that records the call and returns a fixed (text, CER)."""

    def __init__(self, cer: float) -> None:
        self.called = False
        self._cer = cer

    def ocr(self, data: bytes) -> tuple[str, float]:
        self.called = True
        return ("26. An organisation shall not transfer any personal data.", self._cer)


def _image_only_pdf() -> bytes:
    fitz = pytest.importorskip("fitz")  # PyMuPDF (extra: extract)
    doc = fitz.open()
    doc.new_page(width=300, height=200)  # a page with no text layer
    data: bytes = doc.tobytes()
    doc.close()
    return data


def test_scanned_pdf_routes_through_ocr() -> None:
    from ardea.adapters.extract import RoutingExtractor

    ocr = _StubOcr(cer=0.02)
    raw = RawContent(
        url="https://sso.agc.gov.sg/scan.pdf",
        content_type="application/pdf",
        data=_image_only_pdf(),
    )
    doc = RoutingExtractor(ocr=ocr).extract(raw, "SG")
    assert ocr.called  # empty text layer -> OCR engine invoked
    assert doc.doc_type.value == "pdf_scanned"
    assert doc.ocr_cer == 0.02
    assert "shall not transfer" in doc.text
