"""JSON export carries the technical-judge metadata (issue #17).

Slide 15/17 expect the JSON (not the CSV) to surface per-document CER, the source
PDF path, run timing and the model's reasoning, so the technical judge can audit
OCR quality and check for hallucination. The CSV must stay the exact 13-column
submission schema.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ardea.domain.models import (
    OFFICIAL_COLUMNS,
    OUTPUT_COLUMNS,
    CostEstimate,
    DiscoveryTag,
    OutputRow,
    Pillar,
    PipelineResult,
)
from ardea.pipeline import write_outputs


def _result() -> PipelineResult:
    rows = [
        OutputRow(
            economy="SG",
            law_name="PDPA (Transfer) Regulations",
            indicator_id="P6-I4",
            article_section="Section 3",
            discovery_tag=DiscoveryTag.NEW,
            verbatim_snippet="must not transfer",
            source_url="https://sso.agc.gov.sg/SL/scan.pdf",
            ocr_quality_cer=0.0108,
            source_pdf_path="data/fixtures/sg_pdpa_transfer_scanned.pdf",
            raw_context="… comparable to the protection under the Act …",
            reasoning_trace="Matched candidate keyword 'consent'.",
        ),
        OutputRow(
            economy="SG",
            law_name="PDPA 2012",
            indicator_id="P6-I1",
            article_section="Section 26",
            discovery_tag=DiscoveryTag.KNOWN,
            verbatim_snippet="shall not transfer",
            source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        ),
    ]
    return PipelineResult(
        country="SG",
        pillar=Pillar.CROSS_BORDER,
        taxonomy_profile="guide",
        rows=rows,
        cost=CostEstimate(model_version="stub+ocr:tesseract", seconds=1.5, documents=2),
    )


def test_json_has_run_level_technical_fields(tmp_path: Path) -> None:
    paths = write_outputs(_result(), tmp_path)
    doc = json.loads(paths["json"].read_text(encoding="utf-8"))
    # Run timing uses the judge-facing deck's field name `processing_time` (§4.1).
    assert doc["processing_time"] == 1.5
    assert doc["documents"] == 2
    assert doc["model_version"] == "stub+ocr:tesseract"


def test_json_provisions_carry_per_document_technical_fields(tmp_path: Path) -> None:
    paths = write_outputs(_result(), tmp_path)
    provisions = json.loads(paths["json"].read_text(encoding="utf-8"))["provisions"]

    scanned = provisions[0]
    assert scanned["ocr_quality_cer"] == 0.0108
    assert scanned["source_pdf_path"] == "data/fixtures/sg_pdpa_transfer_scanned.pdf"
    assert scanned["raw_context"]
    assert scanned["reasoning_trace"] == "Matched candidate keyword 'consent'."

    html = provisions[1]
    assert html["ocr_quality_cer"] is None  # not OCR'd
    assert html["source_pdf_path"] is None  # not a PDF


def test_csv_stays_the_official_thirteen_columns(tmp_path: Path) -> None:
    paths = write_outputs(_result(), tmp_path)
    # The submission CSV mirrors the official 13-column template exactly.
    with paths["csv"].open(encoding="utf-8-sig") as fh:
        header = next(csv.reader(fh))
    assert tuple(header) == OFFICIAL_COLUMNS
    assert len(OFFICIAL_COLUMNS) == 13
    # The extended CSV carries ARDEA's richer columns for the technical judge.
    with paths["csv_extended"].open(encoding="utf-8-sig") as fh:
        ext_header = next(csv.reader(fh))
    assert tuple(ext_header) == OUTPUT_COLUMNS
    # the technical fields are JSON-only, never leaked into the submission CSV body
    with paths["csv"].open(encoding="utf-8-sig") as fh:
        body = fh.read()
    assert "data/fixtures/sg_pdpa_transfer_scanned.pdf" not in body
