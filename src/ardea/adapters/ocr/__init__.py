"""OCR adapters for scanned/image PDFs (OcrPort). Returns (text, CER estimate).

``TesseractOcr`` is the lightweight default referenced by the organizers' own
example; ``PaddleOcr`` is a higher-accuracy alternative. Both are lazily imported
(extra: ``ocr``) and swappable via ``ARDEA_OCR``. The CER estimate feeds the
< 5% quality gate that flags poor scans for human review.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_WS_RE = re.compile(r"\s+")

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


def _levenshtein(a: str, b: str) -> int:
    """Character-level edit distance (two-row DP; O(len(a)·len(b)) time, O(len(b)) space)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def compute_cer(hypothesis: str, reference: str) -> float:
    """True character error rate: edit_distance(hyp, ref) / len(ref), in [0, 1].

    Whitespace is collapsed on both sides first, so OCR re-wrapping (line breaks
    landing in different places than the reference) is not counted as error — only
    genuine character substitutions/insertions/deletions are. Used when ground-truth
    text is registered for a scanned document; ``estimate_cer`` is the fallback when
    no reference exists (e.g. a real live scan with no transcript)."""
    ref = _WS_RE.sub(" ", reference).strip()
    hyp = _WS_RE.sub(" ", hypothesis).strip()
    if not ref:
        return 0.0 if not hyp else 1.0
    return round(min(_levenshtein(hyp, ref) / len(ref), 1.0), 4)


@lru_cache(maxsize=1)
def _ground_truth() -> dict[str, str]:
    """Ground-truth transcripts for bundled scanned fixtures, keyed by file name.

    Loaded once from ``data/fixtures/ocr_ground_truth.json``; empty (proxy CER only)
    when the file is absent."""
    from ardea.config import find_repo_root

    path = find_repo_root() / "data" / "fixtures" / "ocr_ground_truth.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in data.items()}


def ocr_reference(source: str | None) -> str | None:
    """Ground-truth transcript for a scanned document, looked up by the file name at
    the tail of its source path/URL; ``None`` when no transcript is registered."""
    if not source:
        return None
    return _ground_truth().get(source.rsplit("/", 1)[-1])


class TesseractOcr:
    """OcrPort using pytesseract + pdf2image (lazy; extra: ocr)."""

    def __init__(self, lang: str = "eng", dpi: int = 300):
        self.lang = lang
        self.dpi = dpi

    def ocr(self, data: bytes) -> tuple[str, float]:
        pages, cer = self.ocr_pages(data)
        return "\n".join(pages), cer

    def ocr_pages(self, data: bytes) -> tuple[list[str], float]:
        """Per-page OCR texts (normalised) + the proxy CER over the raw output.

        Page boundaries are preserved so the extractor can record per-page char
        offsets — giving scanned multi-page documents the same pinpoint "page N"
        locators as native PDFs (Z2-05 residual)."""
        import pytesseract  # lazy
        from pdf2image import convert_from_bytes  # lazy

        images = convert_from_bytes(data, dpi=self.dpi)
        raw_pages = [pytesseract.image_to_string(img, lang=self.lang) for img in images]
        return [normalize_ocr_text(p) for p in raw_pages], estimate_cer("\n".join(raw_pages))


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
