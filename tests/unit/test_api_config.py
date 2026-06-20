"""API surface backing the UI's backend-visibility readouts.

/api/config drives the offline-vs-live source badge and recall availability;
/api/gold drives the recall stat; /api/run already carries the technical-judge
fields (issue #17) that the per-row detail panel surfaces.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")  # the API surface needs the `api` extra; skip if absent

from fastapi.testclient import TestClient  # noqa: E402

from ardea.api.app import app  # noqa: E402

client = TestClient(app)


def test_config_reports_adapter_wiring() -> None:
    body = client.get("/api/config").json()
    assert body["crawler"] == "fixture"  # offline-safe default
    assert body["search"] == "seed"
    assert body["llm_default"] == "stub"
    assert "version" in body
    assert isinstance(body["gold_available"], bool)


def test_gold_returns_pillar_codes_or_degrades_cleanly() -> None:
    body = client.get("/api/gold", params={"country": "SG", "pillar": 6}).json()
    assert set(body) >= {"available", "codes"}
    if body["available"]:
        assert body["codes"] and all(c.startswith("P6-") for c in body["codes"])
    else:
        assert body["codes"] == []  # no Round 1 DB / eval extra -> empty, never an error


def test_run_rows_carry_technical_judge_fields() -> None:
    rows = client.post("/api/run", json={"country": "SG", "pillar": 6, "llm": "stub"}).json()[
        "rows"
    ]
    assert rows
    row = rows[0]
    for key in (
        "location_reference",
        "ocr_quality_cer",
        "source_pdf_path",
        "raw_context",
        "reasoning_trace",
    ):
        assert key in row
