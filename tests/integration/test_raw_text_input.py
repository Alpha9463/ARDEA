"""Raw-provision input mode (#50): paste a clause, skip discovery, map it directly.

Exercises the Zone-2 path on supplied text across all three entry points — the
pipeline function, the CLI ``--text`` flag, and the API ``provision_text`` field —
and keeps the anti-hallucination invariant (every exported snippet is verbatim in
the input). Offline (stub LLM), so it is deterministic and needs no network/keys.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import Pillar
from ardea.pipeline import run_pipeline_text

_CLAUSE = (
    "26.—(1) An organisation shall not transfer any personal data to a country or "
    "territory outside Singapore except in accordance with the prescribed requirements "
    "to ensure a comparable standard of protection."
)


@pytest.mark.integration
def test_run_pipeline_text_maps_pasted_clause_without_discovery() -> None:
    result = run_pipeline_text(build_container(get_settings()), "SG", Pillar.CROSS_BORDER, _CLAUSE)

    assert result.country == "SG"
    assert not result.sources  # discovery was skipped — no crawl
    assert result.rows, "the pasted clause should map to at least one P6 indicator"
    assert any(r.indicator_id.startswith("P6-") for r in result.rows)
    # A single pasted clause must not fan out into unrelated absence rows (#49) —
    # those are a full-discovery-run concept, like the third-party treaty rows.
    assert not any(r.notes.startswith("absence_row:") for r in result.rows)
    # anti-hallucination: every exported snippet is verbatim-present in the input.
    normalised_input = " ".join(_CLAUSE.split())
    for r in result.rows:
        assert " ".join(r.verbatim_snippet.split()) in normalised_input


@pytest.mark.integration
def test_cli_text_mode_skips_discovery(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from ardea.cli import app

    result = CliRunner().invoke(
        app, ["--country", "SG", "--pillar", "6", "--text", _CLAUSE, "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert "sources=0" in result.output  # no discovery
    assert (tmp_path / "SG_P6" / "SG_P6.csv").exists()


def test_cli_rejects_empty_text() -> None:
    from typer.testing import CliRunner

    from ardea.cli import app

    result = CliRunner().invoke(app, ["--country", "SG", "--text", "   "])
    assert result.exit_code == 2  # graceful exit on blank input


def test_cli_rejects_oversized_text() -> None:
    from typer.testing import CliRunner

    from ardea.cli import app
    from ardea.pipeline import MAX_PROVISION_CHARS

    result = CliRunner().invoke(app, ["--country", "SG", "--text", "x" * (MAX_PROVISION_CHARS + 1)])
    assert result.exit_code == 2  # bounded so a huge paste can't fan out unbounded LLM calls


def test_api_rejects_oversized_provision_text() -> None:
    from fastapi.testclient import TestClient

    from ardea.api.app import app
    from ardea.pipeline import MAX_PROVISION_CHARS

    client = TestClient(app)
    huge = "x" * (MAX_PROVISION_CHARS + 1)
    r = client.post(
        "/api/run", json={"country": "SG", "pillar": 6, "llm": "stub", "provision_text": huge}
    )
    assert r.status_code == 422  # pydantic max_length rejects before any LLM call


@pytest.mark.integration
def test_api_run_accepts_provision_text() -> None:
    from fastapi.testclient import TestClient

    from ardea.api.app import app

    client = TestClient(app)
    body = client.post(
        "/api/run",
        json={"country": "SG", "pillar": 6, "llm": "stub", "provision_text": _CLAUSE},
    ).json()
    assert body["sources"] == []  # discovery skipped
    assert body["rows"], "pasted clause should map"
    assert any(r["indicator_id"].startswith("P6-") for r in body["rows"])
