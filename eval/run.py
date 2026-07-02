"""Accuracy harness: run ARDEA and score it against the Round 1 gold set.

    python -m eval.run                 # default: SG, Pillars 6 & 7
    python -m eval.run --countries SG,AU,MY

Reports per (country, pillar): indicator-coverage recall vs the ground-truth DB,
provisions found, NEW-evidence count, and citation-fidelity rate (share of
exported snippets that are verbatim-verifiable — an ARDEA invariant, reported so
the number is visible). Writes ``eval/report.md`` + ``eval/report.json``.

Offline (stub) profiles only have a Singapore fixture, so AU/MY appear with zero
coverage until live adapters or more fixtures are added — the harness degrades
gracefully rather than failing.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass

from ardea.config import find_repo_root, get_settings
from ardea.container import build_container
from ardea.domain.absence import ABSENCE_SERVED_BY
from ardea.domain.models import Pillar, ReviewStatus
from ardea.pipeline import run_pipeline
from eval.gold import load_gold


@dataclass
class CellResult:
    country: str
    pillar: int
    gold_indicators: int
    covered_indicators: int
    indicator_recall: float
    provisions_found: int
    new_evidence: int
    citation_fidelity: float
    error: str = ""


def _score_cell(country: str, pillar: int) -> CellResult:
    container = build_container(get_settings())
    gold = load_gold(country)
    gold_codes = gold.codes_for_pillar(pillar)
    try:
        result = run_pipeline(container, country, Pillar(pillar))
    except FileNotFoundError as exc:  # no fixture / source for this country offline
        return CellResult(country, pillar, len(gold_codes), 0, 0.0, 0, 0, 0.0, error=str(exc))

    # Synthesized absence rows (#49) belong in the submission but are NOT discovered
    # evidence — excluding them keeps gold-recall honest (a discovery miss that emits
    # an absence row must not count as a covered indicator).
    real_rows = [r for r in result.rows if r.served_by != ABSENCE_SERVED_BY]
    found_codes = {r.indicator_id for r in real_rows}
    covered = gold_codes & found_codes
    recall = (len(covered) / len(gold_codes)) if gold_codes else 0.0

    exported = [vm for vm in result.verified if vm.status is not ReviewStatus.REJECTED]
    fidelity = (sum(1 for vm in exported if vm.verbatim_ok) / len(exported)) if exported else 1.0

    return CellResult(
        country=country,
        pillar=pillar,
        gold_indicators=len(gold_codes),
        covered_indicators=len(covered),
        indicator_recall=round(recall, 3),
        provisions_found=len(real_rows),
        new_evidence=result.new_evidence_count,
        citation_fidelity=round(fidelity, 3),
    )


def _render_markdown(results: list[CellResult]) -> str:
    lines = [
        "# ARDEA evaluation report",
        "",
        "| Economy | Pillar | Gold indicators | Covered | Recall | Provisions | NEW | Citation fidelity |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        note = f" ⚠️ {r.error.split(':')[0]}" if r.error else ""
        lines.append(
            f"| {r.country} | P{r.pillar} | {r.gold_indicators} | {r.covered_indicators} "
            f"| {r.indicator_recall:.0%} | {r.provisions_found} | {r.new_evidence} "
            f"| {r.citation_fidelity:.0%}{note} |"
        )
    lines += [
        "",
        "_Citation fidelity = share of exported snippets that string-match their source "
        "(an ARDEA invariant — every exported row is verbatim-verified)._",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Score ARDEA against the Round 1 DB.")
    parser.add_argument("--countries", default="SG", help="Comma-separated economy codes.")
    parser.add_argument("--pillars", default="6,7", help="Comma-separated pillars.")
    args = parser.parse_args()

    countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    pillars = [int(p) for p in args.pillars.split(",") if p.strip()]

    results = [_score_cell(c, p) for c in countries for p in pillars]

    out_dir = find_repo_root() / "eval"
    (out_dir / "report.json").write_text(
        json.dumps([asdict(r) for r in results], indent=2), encoding="utf-8"
    )
    report_md = _render_markdown(results)
    (out_dir / "report.md").write_text(report_md, encoding="utf-8")
    print(report_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
