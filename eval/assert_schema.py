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

# Cells the official template marks REQUIRED (must be non-empty on every row).
# Law Number / Ref, Location Reference, Mapping Rationale, Confidence and Notes are
# OPTIONAL; Last Amended is required-but-"blank if never amended", so it is not
# asserted non-empty here.
_REQUIRED_CELLS = (
    "Economy",
    "Law Name",
    "Indicator ID",
    "Article / Section",
    "Discovery Tag",
    "Verbatim Snippet",
    "Source URL",
)


def validate(path: Path, *, allow_empty: bool = False) -> list[str]:
    problems: list[str] = []
    if not path.is_file():
        return [f"file not found: {path}"]
    # utf-8-sig so the Excel BOM the writer emits is stripped before the header check
    # (reading as plain utf-8 would leave "﻿Economy" and spuriously fail).
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return [f"empty file: {path}"]
    header = tuple(rows[0])
    if header != OFFICIAL_COLUMNS:
        problems.append(f"header mismatch:\n  expected {OFFICIAL_COLUMNS}\n  got      {header}")
        return problems  # column mapping is unreliable if the header is wrong
    if len(rows) < 2 and not allow_empty:
        # An economy with NO qualifying provisions legitimately submits a header-only
        # official CSV (absence rows live in the extended CSV/JSON) — callers opt in
        # via --allow-empty for such economies (e.g. Timor-Leste P6); everywhere else
        # an empty file means a broken export and must fail the build.
        problems.append("no data rows (expected at least one provision)")
    idx = {name: i for i, name in enumerate(header)}
    for n, row in enumerate(rows[1:], start=2):
        for col in _REQUIRED_CELLS:
            if not (row[idx[col]] or "").strip():
                problems.append(f"row {n}: required cell '{col}' is empty")
        url = row[idx["Source URL"]]
        if "\n" in url or " ; " in url:
            problems.append(f"row {n}: Source URL must be a single direct URL, got {url!r}")
        economy = row[idx["Economy"]].strip()
        if len(economy) <= 3 and economy.isupper():
            problems.append(
                f"row {n}: Economy should be the official UN name, not code {economy!r}"
            )
    return problems


def main(argv: list[str]) -> int:
    allow_empty = "--allow-empty" in argv
    argv = [a for a in argv if a != "--allow-empty"]
    if len(argv) != 1:
        print("usage: python -m eval.assert_schema [--allow-empty] <output.csv>", file=sys.stderr)
        return 2
    problems = validate(Path(argv[0]), allow_empty=allow_empty)
    if problems:
        for p in problems:
            print(f"FAIL: {p}", file=sys.stderr)
        return 1
    print(f"OK: {argv[0]} matches the official output schema with data rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
