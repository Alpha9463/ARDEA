"""OCR path: CER quality gate (pure) + scanned-PDF routing to the OcrPort.

A scanned/image PDF has an (almost) empty text layer, so RoutingExtractor must
route it through the OcrPort and surface the CER estimate for the < 5% review
gate (RDTII brief). The routing test needs PyMuPDF (extra: extract) to synthesize
an image-only PDF, so it skips where that is absent (e.g. the offline CI
profile); estimate_cer is a pure function and always runs.
"""

from __future__ import annotations

import pytest

from ardea.adapters.ocr import compute_cer, estimate_cer, normalize_ocr_text, ocr_reference
from ardea.ports import RawContent


def test_estimate_cer_low_for_clean_text() -> None:
    assert estimate_cer("An organisation shall not transfer personal data") < 0.2


def test_normalize_ocr_repairs_section_em_dash() -> None:
    # Tesseract reads the drafting em-dash in "3.—(1)" as "3.?(1)"; without the
    # dash back, the section chunker cannot segment the OCR'd provision.
    assert "3.—(1)" in normalize_ocr_text("3.?(1) An organisation must not transfer data.")
    # the dash degrades into several glyphs across engines/scans — repair them all
    assert "12A.—(" in normalize_ocr_text("12A.~(2) text")
    assert "5.—(" in normalize_ocr_text("5.=(3) text")


def test_normalize_ocr_is_idempotent_on_clean_text() -> None:
    clean = "26.—(1) An organisation shall not transfer personal data overseas."
    assert normalize_ocr_text(clean) == clean


def test_normalize_ocr_leaves_ordinary_prose_untouched() -> None:
    # A stray "?" that is not a line-leading section marker must not be rewritten.
    prose = "Is consent required? The transfer rules in regulation 8 then apply."
    assert normalize_ocr_text(prose) == prose


def test_ocr_cer_gate_downgrades_confident_mapping_on_poor_scan() -> None:
    """A poor scan (high CER) can never auto-accept, however confident the mapper."""
    from types import SimpleNamespace

    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.discovery import KnownProvisionIndex
    from ardea.domain.models import Chunk, Document, DocumentType, Pillar, ReviewStatus
    from ardea.pipeline.nodes import RankedCandidate, _verify_and_route

    container = build_container(get_settings())
    spec = container.registry.regulatory_for_pillar(Pillar.CROSS_BORDER)[0]
    text = "26. An organisation shall not transfer personal data overseas without consent."
    chunk = Chunk(
        id="c",
        document_id="d",
        article_ref="Section 26",
        text=text,
        char_start=0,
        char_end=len(text),
    )
    prov = SimpleNamespace(
        verbatim_excerpt="shall not transfer personal data overseas",
        mapping_rationale="cross-border transfer restriction",
        conflict_detected=False,
        reasoning_trace="",
        confidence=0.95,
    )
    known = KnownProvisionIndex()
    # Issue #36: routing now decides on the CALIBRATED confidence, which auto-accepts
    # only on real corroboration (not the model's self-report alone). Thread a Pass-1
    # candidate with a full keyword match so this mapping is genuinely auto-acceptable
    # — that is exactly what the scan-quality gate must override for the dirty twin.
    rc = RankedCandidate(spec=spec, semantic=0.0, keyword=1.0, final_rank=1.1)

    def _doc(cer: float, did: str) -> Document:
        return Document(
            id=did,
            country="SG",
            source_url="https://sso.agc.gov.sg/scan.pdf",
            doc_type=DocumentType.PDF_SCANNED,
            title="Scanned Regs",
            text=text,
            page_count=1,
            ocr_cer=cer,
        )

    clean = _verify_and_route(
        container, _doc(0.01, "d1"), chunk, prov, spec, "SG", known, ranked=rc
    )
    dirty = _verify_and_route(
        container, _doc(0.20, "d2"), chunk, prov, spec, "SG", known, ranked=rc
    )

    assert clean.verbatim_ok and dirty.verbatim_ok
    assert clean.status is ReviewStatus.AUTO_ACCEPT  # clean scan + confident -> auto-accept
    assert dirty.status is ReviewStatus.REVIEW  # poor scan -> forced human review


def test_estimate_cer_high_for_garble() -> None:
    # Vowel-less tokens are the OCR-garble signal the proxy keys on.
    assert estimate_cer("rn th nst shll nt trnsfr dt") > 0.5


def test_estimate_cer_empty_is_worst() -> None:
    assert estimate_cer("") == 1.0


# --- true CER (edit distance vs ground truth) -------------------------------


def test_compute_cer_identical_is_zero() -> None:
    assert (
        compute_cer("An organisation shall not transfer", "An organisation shall not transfer")
        == 0.0
    )


def test_compute_cer_counts_substitutions() -> None:
    # 3 wrong characters out of a 100-char reference -> 0.03.
    assert compute_cer("x" * 3 + "a" * 97, "a" * 100) == 0.03


def test_compute_cer_ignores_whitespace_rewrapping() -> None:
    # OCR re-wraps lines differently than the reference; that is not an error.
    ref = "129.—(1) A data user shall not transfer any personal data outside Malaysia."
    rewrapped = "129.—(1) A data user shall not\ntransfer any personal   data outside Malaysia."
    assert compute_cer(rewrapped, ref) == 0.0


def test_compute_cer_empty_hypothesis_is_worst_and_bounded() -> None:
    assert compute_cer("", "a" * 50) == 1.0
    assert compute_cer("a" * 999, "abc") == 1.0  # clamped to 1.0, never above


def test_ocr_reference_keys_on_filename_tail() -> None:
    # Bundled fixtures have a registered transcript; lookup tolerates full paths/URLs.
    assert ocr_reference("my_pdpa_transfer_scanned.pdf") is not None
    assert ocr_reference("/abs/data/fixtures/my_pdpa_transfer_scanned.pdf") is not None
    assert ocr_reference("https://lom.agc.gov.my/akta/my_pdpa_transfer_scanned.pdf") is not None
    # an unregistered scan (e.g. a real live document) has no transcript
    assert ocr_reference("https://sso.agc.gov.sg/scan.pdf") is None
    assert ocr_reference(None) is None


def test_ground_truth_matches_fixture_generator() -> None:
    """The MY/AU transcripts in ocr_ground_truth.json must equal the text the fixture
    generator renders into the scans, so the CER reference can't silently drift from
    the image."""
    import importlib.util
    import json

    pytest.importorskip("fitz")  # the generator imports PyMuPDF + PIL at module load
    pytest.importorskip("PIL")
    from ardea.config import find_repo_root

    root = find_repo_root()
    spec = importlib.util.spec_from_file_location(
        "_msf", root / "scripts" / "make_scanned_fixtures.py"
    )
    assert spec and spec.loader
    msf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(msf)
    gt = json.loads(
        (root / "data" / "fixtures" / "ocr_ground_truth.json").read_text(encoding="utf-8")
    )
    for name, doc in msf.DOCS.items():
        expected = msf.full_text(doc)
        assert (
            gt[name] == expected
        ), f"ground-truth transcript drifted from the generator for {name}"


def test_every_bundled_scan_has_a_wellformed_transcript() -> None:
    """Offline guard covering ALL scanned fixtures — including the hand-made SG scan,
    which the generator-drift test above cannot reach (it is intentionally absent from
    make_scanned_fixtures.py DOCS). The transcript keys must be exactly the bundled
    ``*_scanned.pdf`` files (so a scan or transcript can't be added/removed without its
    counterpart), and every transcript must be a non-empty, section-marked string."""
    import json

    from ardea.config import find_repo_root

    fixtures = find_repo_root() / "data" / "fixtures"
    gt = json.loads((fixtures / "ocr_ground_truth.json").read_text(encoding="utf-8"))
    bundled = {p.name for p in fixtures.glob("*_scanned.pdf")}
    assert set(gt) == bundled, "transcript set must match the bundled scanned fixtures exactly"
    assert "sg_pdpa_transfer_scanned.pdf" in gt  # the hand-made SG scan specifically
    for name, text in gt.items():
        assert isinstance(text, str) and text.strip(), f"empty transcript for {name}"
        assert ".—(" in text, f"transcript for {name} has no section marker"


def test_routing_promotes_proxy_to_true_cer_when_reference_registered(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """When a transcript is registered for the scanned source, the extractor replaces
    the proxy CER with the true edit-distance CER against that transcript."""
    import ardea.adapters.extract as extract_mod
    from ardea.adapters.extract import RoutingExtractor

    reference = "26. An organisation shall not transfer any personal data."
    # Stub OCR returns text with one wrong character vs the reference.
    ocr_text = "26. An organisation shall nXt transfer any personal data."
    monkeypatch.setattr(extract_mod, "ocr_reference", lambda _src: reference)

    class _Ocr:
        def ocr(self, data: bytes) -> tuple[str, float]:
            return (ocr_text, 0.20)  # deliberately wrong proxy, must be overridden

    raw = RawContent(
        url="https://lom.agc.gov.my/akta/Act709-scanned.pdf",
        content_type="application/pdf",
        data=_image_only_pdf(),
        source_path="data/fixtures/my_pdpa_transfer_scanned.pdf",
    )
    doc = RoutingExtractor(ocr=_Ocr()).extract(raw, "MY")
    assert doc.doc_type.value == "pdf_scanned"
    assert doc.ocr_cer == compute_cer(ocr_text, reference)  # true CER, not the 0.20 proxy
    assert doc.ocr_cer is not None and 0.0 < doc.ocr_cer < 0.05  # one char in ~57


class _StubOcr:
    """OcrPort that records the call and returns a fixed (text, CER)."""

    def __init__(self, cer: float) -> None:
        self.called = False
        self._cer = cer

    def ocr(self, data: bytes) -> tuple[str, float]:
        self.called = True
        return ("26. An organisation shall not transfer any personal data.", self._cer)


def _image_only_pdf(pages: int = 1) -> bytes:
    fitz = pytest.importorskip("fitz")  # PyMuPDF (extra: extract)
    doc = fitz.open()
    for _ in range(pages):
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


def test_scanned_multi_page_pdf_gets_real_page_locators() -> None:
    """A paginated OCR backend (``ocr_pages``) must give a scanned multi-page PDF
    per-page char offsets, so a citation on the second page resolves to page 2 —
    the same pinpoint locators native PDFs get (previously verified only by hand)."""
    from ardea.adapters.extract import RoutingExtractor

    page_one = "126. First-page provisions of the scanned gazette."
    page_two = "129. An organisation shall not transfer personal data outside Malaysia."

    class _PagedOcr:
        def ocr(self, data: bytes) -> tuple[str, float]:
            return ("\n".join((page_one, page_two)), 0.01)

        def ocr_pages(self, data: bytes) -> tuple[list[str], float]:
            return ([page_one, page_two], 0.01)

    raw = RawContent(
        url="https://example.gov.my/gazette-scanned.pdf",
        content_type="application/pdf",
        data=_image_only_pdf(pages=2),
    )
    doc = RoutingExtractor(ocr=_PagedOcr()).extract(raw, "MY")
    assert doc.doc_type.value == "pdf_scanned"
    # Behavioural contract only (the page-join separator is an internal detail):
    # both pages got an offset, and a second-page citation resolves to page 2.
    assert doc.page_offsets is not None and len(doc.page_offsets) == 2
    assert doc.page_for_offset(0) == 1
    assert doc.page_for_offset(doc.text.index(page_two)) == 2
