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


def test_gold_unavailable_when_workbook_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deterministic (no reliance on whether the untracked DB is present): when gold
    loads to an empty set, /api/gold reports available=false — the loader degrades
    to empty instead of raising, so 'empty' must not read as 'available, 0 recall'."""
    import eval.gold as gold_mod

    monkeypatch.setattr(gold_mod, "load_gold", lambda *a, **k: gold_mod.GoldSet("SG", []))
    body = client.get("/api/gold", params={"country": "SG", "pillar": 6}).json()
    assert body["available"] is False and body["codes"] == []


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


def test_run_stream_emits_live_events_then_result() -> None:
    import json

    r = client.get("/api/run/stream", params={"country": "SG", "pillar": 6, "llm": "stub"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = [
        json.loads(line[6:])
        for line in r.text.splitlines()
        if line.startswith("data: ") and line[6:].strip() not in ("", "{}")
    ]
    types = {e["type"] for e in events}
    assert "discovery.source" in types  # streamed as the crawl gates each source
    assert "discovery.document" in types
    assert "mapping.verified" in types
    result = next(e["result"] for e in events if e["type"] == "result")
    assert result["rows"]  # the final event carries the complete PipelineResult


def test_source_serves_html_fixture_body() -> None:
    """The HTML audit viewer renders the source via /api/source. RawContent.data
    defaults to b"" (HTML payload lives in .text), so the endpoint must fall back
    to .text — else it returns a 200 with an EMPTY body and the audit iframe is
    blank (the bug that shipped: PDFs worked, HTML didn't)."""
    url = "https://sso.agc.gov.sg/Act/PDPA2012"  # a bundled HTML fixture
    r = client.get("/api/source", params={"url": url})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert len(r.content) > 0
    assert "Personal Data Protection Act" in r.text  # real body, not an empty shell


def test_source_404s_for_unregistered_url() -> None:
    # manifest-gated: never an open proxy.
    r = client.get("/api/source", params={"url": "https://example.com/not-a-fixture"})
    assert r.status_code == 404


def test_run_accepts_source_crawler_override() -> None:
    # the UI's Offline/Live toggle sends crawler=fixture|playwright per request;
    # fixture (offline) must work without touching the network.
    r = client.post(
        "/api/run", json={"country": "SG", "pillar": 6, "llm": "stub", "crawler": "fixture"}
    )
    assert r.status_code == 200
    assert r.json()["rows"]
