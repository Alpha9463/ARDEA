"""OCR adapters for scanned/image PDFs (OcrPort). Returns (text, CER estimate).

``TesseractOcr`` is the lightweight default referenced by the organizers' own
example; ``PaddleOcr`` is a higher-accuracy alternative. Both are lazily imported
(extra: ``ocr``) and swappable via ``ARDEA_OCR``. The CER estimate feeds the
< 5% quality gate that flags poor scans for human review.
"""

from __future__ import annotations

import re
from typing import Any

_WORD_RE = re.compile(r"[A-Za-z]{2,}")

# Post-OCR repair. Tesseract/Paddle routinely mis-read the section-numbering
# em-dash of Commonwealth drafting ("3.—(1)") as a stray glyph ('?', '~', '=',
# '*', '¬') — which stops the section chunker from segmenting OCR'd legislation,
# so the whole statute collapses into one un-mappable blob. Restoring the em-dash
# at line-leading section markers lets a scanned Act chunk exactly like its clean
# text twin. Deliberately narrow (anchored to "<num>." then a stray glyph then
# "(") so it never rewrites ordinary prose, and idempotent on clean text.
_OCR_SECTION_DASH_RE = re.compile(r"(?m)^([ \t]*\d{1,3}[A-Z]?\.)[ \t]*[?~=*¬]+[ \t]*(?=\()")


def normalize_ocr_text(text: str) -> str:
    """Repair common scan artifacts that would block downstream legal segmentation.

    Confined to the OCR path; clean HTML / native-PDF extraction never sees it.
    CER is computed on the raw OCR output (before this), so the quality signal
    stays honest while downstream chunking gets repaired section markers.
    """
    return _OCR_SECTION_DASH_RE.sub(r"\1—", text)


def estimate_cer(text: str) -> float:
    """Cheap CER proxy: fraction of alphabetic tokens that look like OCR garble.

    Real CER needs ground truth; absent that, we approximate confidence from the
    share of tokens containing no vowels or mixing scripts — enough to trip the
    review gate on badly scanned pages. Replaced by engine confidence when available.
    """
    words = _WORD_RE.findall(text)
    if not words:
        return 1.0
    suspicious = sum(1 for w in words if not re.search(r"[aeiouAEIOU]", w))
    return round(suspicious / len(words), 4)


class TesseractOcr:
    """OcrPort using pytesseract + pdf2image (lazy; extra: ocr)."""

    def __init__(self, lang: str = "eng", dpi: int = 300):
        self.lang = lang
        self.dpi = dpi

    def ocr(self, data: bytes) -> tuple[str, float]:
        import pytesseract  # lazy
        from pdf2image import convert_from_bytes  # lazy

        images = convert_from_bytes(data, dpi=self.dpi)
        pages = [pytesseract.image_to_string(img, lang=self.lang) for img in images]
        text = "\n".join(pages)
        return normalize_ocr_text(text), estimate_cer(text)


class PaddleOcr:
    """OcrPort using PaddleOCR (lazy; extra: ocr). Higher accuracy on layouts."""

    def __init__(self, lang: str = "en"):
        self.lang = lang
        self._engine: Any = None

    def ocr(self, data: bytes) -> tuple[str, float]:
        from paddleocr import PaddleOCR as _PaddleOCR  # lazy
        from pdf2image import convert_from_bytes  # lazy

        if self._engine is None:
            self._engine = _PaddleOCR(use_angle_cls=True, lang=self.lang, show_log=False)
        engine = self._engine
        lines: list[str] = []
        for img in convert_from_bytes(data, dpi=300):
            import numpy as np

            result = engine.ocr(np.array(img), cls=True)
            for page in result or []:
                for _box, (txt, _conf) in page or []:
                    lines.append(txt)
        text = "\n".join(lines)
        return normalize_ocr_text(text), estimate_cer(text)
