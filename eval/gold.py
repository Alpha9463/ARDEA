"""Parse the ESCAP Round 1 / Round 2 Databases into a gold set for scoring.

The per-country sheets use RDTII indicator numbering (``6.1`` ... ``7.5``); we
translate those to the ``P6-I1`` codes ARDEA emits. Only Pillars 6 & 7 rows with
a real indicator id are kept. Requires the ``eval`` extra (openpyxl).

Both organiser workbooks are supported: Round 1 (Singapore/Australia/Malaysia)
and Round 2 (China/India/Indonesia/Lao PDR/Mongolia/Russian Federation/Thailand).
Each economy's sheet name is unique across the two files, so the loader opens
whichever workbook actually contains the sheet — searching both the untracked
``Database/`` directory (where the organiser files land locally) and the
``samples/`` path. Absence is normal on a bare clone / CI, so a missing file
degrades to an empty gold set rather than erroring.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ardea.config import find_repo_root

_INDICATOR_RE = re.compile(r"^([67])\.(\d+)$")
# First candidate wins; both dirs are searched (Database/ is the local organiser
# drop, samples/ is the documented eval location). Round 1 file first for the
# SG/AU/MY overlap-free sheet names.
_DB_RELPATHS = (
    "samples/ESCAP-RDTII-2.1_ Round 1 Database.xlsx",
    "Database/ESCAP-RDTII-2.1_ Round 1 Database.xlsx",
    "Database/ESCAP-RDTII-2.1_ Round 2 Database.xlsx",
    "samples/ESCAP-RDTII-2.1_ Round 2 Database.xlsx",
)

_SHEET_BY_COUNTRY = {
    # Round 1 (mandatory sample economies)
    "SG": "Singapore",
    "AU": "Australia",
    "MY": "Malaysia",
    # Round 2 (final-round economies)
    "CN": "China",
    "IN": "India",
    "ID": "Indonesia",
    "LA": "Lao PDR",
    "MN": "Mongolia",
    "RU": "Russian Federation",
    "TH": "Thailand",
}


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


def _find_workbook(sheet: str, explicit: Path | None) -> Path | None:
    """The first candidate workbook that actually contains ``sheet`` (Round 1 vs
    Round 2 is decided by which file has the economy's sheet); None if none found.
    ``explicit`` overrides the search (used by tests)."""
    import openpyxl  # lazy (extra: eval)

    root = find_repo_root()
    candidates = [explicit] if explicit else [root / rel for rel in _DB_RELPATHS]
    for path in candidates:
        if path is None or not path.is_file():
            continue
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except OSError:
            continue
        has = sheet in wb.sheetnames
        wb.close()
        if has:
            return path
    return None


def load_gold(country: str, db_path: Path | None = None) -> GoldSet:
    import openpyxl  # lazy (extra: eval)

    sheet = _SHEET_BY_COUNTRY.get(country.upper())
    if sheet is None:
        return GoldSet(country=country.upper(), provisions=[])
    path = _find_workbook(sheet, db_path)
    if path is None:  # organiser workbook absent (bare clone / CI) — empty gold set
        return GoldSet(country=country.upper(), provisions=[])
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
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
