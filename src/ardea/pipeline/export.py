"""Export (L5): write the submission artifacts.

Produces, into ``<out_dir>/``:
  * ``<C>_P<n>.csv``         — the policy-judge artifact, exact template columns.
  * ``<C>_P<n>.json``        — the technical-judge artifact (rows + run metadata).
  * ``discovery_log.json``   — every source seen and how it was judged.
  * ``cost_estimate.json``   — token + USD accounting for the run.

XLSX export (per-country tabs) is added with the ``eval`` extra; CSV+JSON are the
required formats and need no third-party libraries.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ardea.domain.countries import official_name
from ardea.domain.models import OFFICIAL_COLUMNS, OUTPUT_COLUMNS, PipelineResult


def write_outputs(result: PipelineResult, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{result.country}_P{int(result.pillar)}"
    paths: dict[str, Path] = {}

    # Policy-judge submission CSV — EXACT official template columns/order.
    csv_path = out_dir / f"{stem}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(OFFICIAL_COLUMNS)
        for row in result.rows:
            writer.writerow(row.as_official_row())
    paths["csv"] = csv_path

    # Extended CSV — ARDEA's richer columns (Pillar/Coverage/Sector/Relevance/
    # RDTII Score/Flag) for the technical judge; not the official submission file.
    ext_path = out_dir / f"{stem}_extended.csv"
    with ext_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(OUTPUT_COLUMNS)
        for row in result.rows:
            writer.writerow(row.as_ordered())
    paths["csv_extended"] = ext_path

    json_path = out_dir / f"{stem}.json"
    json_path.write_text(
        json.dumps(
            {
                # Same value space as every row's Economy: the official UN name.
                "economy": official_name(result.country),
                "pillar": int(result.pillar),
                "taxonomy_profile": result.taxonomy_profile,
                "model_version": result.cost.model_version,
                "processing_time_seconds": round(result.cost.seconds, 3),
                "documents": result.cost.documents,
                "new_evidence_count": result.new_evidence_count,
                "pillar_score": result.pillar_score.model_dump(mode="json")
                if result.pillar_score
                else None,
                "provisions": [row.model_dump(mode="json") for row in result.rows],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    paths["json"] = json_path

    discovery_path = out_dir / "discovery_log.json"
    discovery_path.write_text(
        json.dumps(
            [s.model_dump(mode="json") for s in result.sources], indent=2, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    paths["discovery_log"] = discovery_path

    cost_path = out_dir / "cost_estimate.json"
    cost_path.write_text(result.cost.model_dump_json(indent=2), encoding="utf-8")
    paths["cost_estimate"] = cost_path

    return paths
