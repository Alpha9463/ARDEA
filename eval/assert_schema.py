"""Validate that an output CSV matches the official template exactly.

Used by CI's smoke job and runnable locally:

    python -m eval.assert_schema data/outputs/SG_P6/SG_P6.csv

Exits non-zero on a header mismatch or empty output, so a broken export fails
the build instead of silently shipping.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from ardea.domain.models import OFFICIAL_COLUMNS


def validate(path: Path) -> list[str]:
    problems: list[str] = []
    if not path.is_file():
        return [f"file not found: {path}"]
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return [f"empty file: {path}"]
    header = tuple(rows[0])
    if header != OFFICIAL_COLUMNS:
        problems.append(f"header mismatch:\n  expected {OFFICIAL_COLUMNS}\n  got      {header}")
    if len(rows) < 2:
        problems.append("no data rows (expected at least one provision)")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m eval.assert_schema <output.csv>", file=sys.stderr)
        return 2
    problems = validate(Path(argv[0]))
    if problems:
        for p in problems:
            print(f"FAIL: {p}", file=sys.stderr)
        return 1
    print(f"OK: {argv[0]} matches the official output schema with data rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
