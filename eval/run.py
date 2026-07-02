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
from ardea.domain.indicators import IndicatorRegistry, IndicatorSpec
from ardea.domain.models import Pillar, ReviewStatus
from ardea.pipeline import run_pipeline
from eval.gold import GoldSet, load_gold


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
    covered_by_mining: int = 0
    covered_by_absence: int = 0
    error: str = ""


def _is_inverted(spec: IndicatorSpec) -> bool:
    """An inverted-polarity indicator scores its TOP band (``"1"``) for the *absence*
    of a measure (e.g. 7.2 "1 = No cybersecurity legal framework"). For these, a gold
    ``raw_score`` of 0 means the strongest measure is PRESENT, not absent — so 0 must
    not be read as a genuine absence. Derived from the rubric text so it can't drift
    from ``configs/indicators.yaml``."""
    top = spec.scoring.get("1", "").lower()
    return any(token in top for token in ("no ", "none", "not "))


def _genuine_absence_codes(gold: GoldSet, registry: IndicatorRegistry, pillar: int) -> set[str]:
    """Gold codes whose substantive finding is a genuine absence of any measure —
    polarity-aware: a *normal* indicator is absent at score 0, an *inverted* one at
    its top score. A code with any gold row asserting a measure is excluded."""
    by_code: dict[str, list[float]] = {}
    for prov in gold.provisions:
        if prov.indicator_code.startswith(f"P{pillar}-"):
            by_code.setdefault(prov.indicator_code, []).append(prov.raw_score or 0.0)
    absent: set[str] = set()
    for code, scores in by_code.items():
        spec = registry.get(code)
        if spec is None:
            continue
        if _is_inverted(spec):
            if all(s >= 1.0 for s in scores):  # top band on every row = no measure
                absent.add(code)
        elif all(s == 0.0 for s in scores):
            absent.add(code)
    return absent


def _score_cell(country: str, pillar: int) -> CellResult:
    container = build_container(get_settings())
    gold = load_gold(country)
    gold_codes = gold.codes_for_pillar(pillar)
    try:
        result = run_pipeline(container, country, Pillar(pillar))
    except FileNotFoundError as exc:  # no fixture / source for this country offline
        return CellResult(country, pillar, len(gold_codes), 0, 0.0, 0, 0, 0.0, error=str(exc))

    # Two honest ways to cover a gold indicator:
    #  1. mine a real provision for it (discovery hit — the normal case), OR
    #  2. correctly REPRODUCE a genuine absence: gold found no measure (polarity-aware)
    #     and ARDEA emitted a synthesized absence row (#49) rather than a wrong provision.
    # Absence rows are otherwise NOT discovered evidence, so they only ever credit a
    # code that gold itself scores as a genuine absence — a discovery miss that emits an
    # absence row for a gold-PRESENT indicator still counts as a miss.
    real_rows = [r for r in result.rows if r.served_by != ABSENCE_SERVED_BY]
    mined_codes = {r.indicator_id for r in real_rows}
    absence_codes = {r.indicator_id for r in result.rows if r.served_by == ABSENCE_SERVED_BY}

    covered_mining = gold_codes & mined_codes
    covered_absence = _genuine_absence_codes(gold, container.registry, pillar) & absence_codes
    covered = covered_mining | covered_absence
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
        covered_by_mining=len(covered_mining),
        covered_by_absence=len(covered_absence),
    )


def _render_markdown(results: list[CellResult]) -> str:
    lines = [
        "# ARDEA evaluation report",
        "",
        "| Economy | Pillar | Gold indicators | Covered | (mined / absence-matched) "
        "| Recall | Provisions | NEW | Citation fidelity |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        note = f" ⚠️ {r.error.split(':')[0]}" if r.error else ""
        lines.append(
            f"| {r.country} | P{r.pillar} | {r.gold_indicators} | {r.covered_indicators} "
            f"| {r.covered_by_mining} / {r.covered_by_absence} "
            f"| {r.indicator_recall:.0%} | {r.provisions_found} | {r.new_evidence} "
            f"| {r.citation_fidelity:.0%}{note} |"
        )
    lines += [
        "",
        "_Covered = gold indicators ARDEA reproduced, either by **mining** a real "
        "provision or by correctly **reproducing a genuine absence** (gold found no "
        "measure and ARDEA emitted a cited absence row instead of a wrong provision; "
        "polarity-aware, so an inverted indicator's score-0 'framework exists' is never "
        "mistaken for an absence)._",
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
