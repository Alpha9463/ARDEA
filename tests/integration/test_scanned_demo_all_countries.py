"""The scanned-PDF OCR demo runs for every supported economy, in any mode.

A bundled image-only print copy per economy guarantees the discover -> OCR -> map
path is exercised offline *and* live: live government portals only ever serve
clean, text-layered documents, so without the bundled scan the OCR path would
never run in live mode. The ``FallbackCrawler`` serves those scans from the local
fixture when the (synthetic) live URL fails, scoped to an explicit allowlist so a
real live failure is never masked.
"""

from __future__ import annotations

import pytest

from ardea.adapters.crawler import FallbackCrawler, FixtureCrawler
from ardea.config import find_repo_root, get_settings, load_authorities
from ardea.container import _bundled_scan_urls, build_container
from ardea.domain.models import DocumentType, Pillar
from ardea.pipeline.discovery import DiscoveryAgent
from ardea.ports import RawContent

SCAN_URL = {
    "SG": "https://sso.agc.gov.sg/SL/PDPA-TransferRegs-2021.pdf",
    "AU": "https://www.legislation.gov.au/C2012A00063/scanned.pdf",
    "MY": "https://lom.agc.gov.my/akta/Act709-scanned.pdf",
}


def _require_ocr_extra() -> None:
    pytest.importorskip("pytesseract")
    pytest.importorskip("pdf2image")
    # The Python wrappers can be installed while the Tesseract/poppler BINARIES are
    # not (e.g. a bare clone with .[ocr] but no system OCR). Skip on the binary too,
    # so this SKIPs rather than FAILs — matching the sibling OCR tests' guard.
    import shutil

    if shutil.which("tesseract") is None:
        pytest.skip("tesseract binary not installed")


@pytest.mark.integration
@pytest.mark.parametrize("country", ["SG", "AU", "MY"])
def test_scanned_document_surfaces_for_every_economy(country: str) -> None:
    """Each economy discovers an image-only PDF that routes through OCR — this is
    what makes the UI's scanned-source OCR view appear."""
    _require_ocr_extra()
    result = DiscoveryAgent(build_container(get_settings())).run(country, Pillar.CROSS_BORDER)

    scanned = [d for d in result.documents if d.doc_type is DocumentType.PDF_SCANNED]
    assert scanned, f"expected a scanned (OCR'd) document for {country}"
    doc = scanned[0]
    assert doc.source_url == SCAN_URL[country]
    assert doc.ocr_cer is not None and doc.ocr_cer < 0.05  # clean scan, below the review gate


def test_fallback_crawler_serves_bundled_scan_when_live_fetch_fails() -> None:
    """In live mode the synthetic scan URL 404s on the real portal; the fallback
    serves the bundled fixture so OCR still runs. Non-allowlisted failures re-raise."""

    class _DeadPrimary:
        def fetch(self, url: str) -> RawContent:
            raise ConnectionError("live portal 404")

    fixtures = FixtureCrawler(find_repo_root() / "data" / "fixtures")
    bundled = _bundled_scan_urls(load_authorities())
    crawler = FallbackCrawler(_DeadPrimary(), fixtures, bundled)

    raw = crawler.fetch(SCAN_URL["MY"])  # allowlisted -> served from fixture
    assert raw.content_type.endswith("pdf") or raw.data

    with pytest.raises(ConnectionError):  # not allowlisted -> propagate the live error
        crawler.fetch("https://example.gov/not-a-bundled-scan")
