"""Parse the ESCAP Round 1 Database into a gold set for scoring.

The per-country sheets use RDTII indicator numbering (``6.1`` ... ``7.5``); we
translate those to the ``P6-I1`` codes ARDEA emits. Only Pillars 6 & 7 rows with
a real indicator id are kept. Requires the ``eval`` extra (openpyxl).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ardea.config import find_repo_root

_INDICATOR_RE = re.compile(r"^([67])\.(\d+)$")
_DB_RELPATH = "samples/ESCAP-RDTII-2.1_ Round 1 Database.xlsx"

_SHEET_BY_COUNTRY = {"SG": "Singapore", "AU": "Australia", "MY": "Malaysia"}


@dataclass
class GoldProvision:
    country: str
    indicator_code: str  # P6-I1
    raw_score: float | None
    law: str
    references: list[str] = field(default_factory=list)


@dataclass
class GoldSet:
    country: str
    provisions: list[GoldProvision]

    def indicator_codes(self) -> set[str]:
        return {p.indicator_code for p in self.provisions}

    def codes_for_pillar(self, pillar: int) -> set[str]:
        return {c for c in self.indicator_codes() if c.startswith(f"P{pillar}-")}


def _to_code(indicator_id: str) -> str | None:
    m = _INDICATOR_RE.match(indicator_id.strip())
    if not m:
        return None
    return f"P{m.group(1)}-I{int(m.group(2))}"


def database_path() -> Path:
    return find_repo_root() / _DB_RELPATH


def load_gold(country: str, db_path: Path | None = None) -> GoldSet:
    import openpyxl  # lazy (extra: eval)

    sheet = _SHEET_BY_COUNTRY.get(country.upper())
    if sheet is None:
        return GoldSet(country=country.upper(), provisions=[])
    path = db_path or database_path()
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet not in wb.sheetnames:
        wb.close()
        return GoldSet(country=country.upper(), provisions=[])
    ws = wb[sheet]
    provisions: list[GoldProvision] = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or len(row) < 8:
            continue
        indicator_id = str(row[1]).strip() if row[1] is not None else ""
        code = _to_code(indicator_id)
        if code is None:
            continue
        raw = row[2]
        refs = [str(c) for c in row[7:] if c and str(c).startswith("http")]
        provisions.append(
            GoldProvision(
                country=country.upper(),
                indicator_code=code,
                raw_score=float(raw) if isinstance(raw, int | float) else None,
                law=str(row[3]) if row[3] else "",
                references=refs,
            )
        )
    wb.close()
    return GoldSet(country=country.upper(), provisions=provisions)
