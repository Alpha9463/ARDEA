"""Pin the official submission schema to OUTPUT_TEMPLATE_31MAY.xlsx, byte for byte.

The organisers' Instructions sheet says "Column names and order must match this
template exactly. Judges validate programmatically" — so the constants below are
TRANSCRIBED character-for-character from the template's "Output Data" sheet and
hardcoded here. That way any drift in OFFICIAL_COLUMNS (or DiscoveryTag) fails CI
even on a fresh clone where the untracked organiser xlsx is absent. The xlsx-backed
tests cross-check the transcription against the real file whenever it is present.
Hardens issue #40 (official 13-column CSV export).
"""

from __future__ import annotations

from typing import Any

import pytest

from ardea.config import find_repo_root
from ardea.domain.models import OFFICIAL_COLUMNS, DiscoveryTag

# "Output Data"!A4:M4 — the header row (rows 1-2 are titles, row 3 the flags row).
TEMPLATE_HEADERS: tuple[str, ...] = (
    "Economy",
    "Law Name",
    "Law Number / Ref",
    "Last Amended",
    "Indicator ID",
    "Article / Section",
    "Discovery Tag",
    "Location Reference",
    "Verbatim Snippet",
    "Mapping Rationale",
    "Source URL",
    "Confidence",
    "Notes",
)

# "Output Data"!A3:M3 flags each column REQUIRED or OPTIONAL; these are the REQUIRED ones.
TEMPLATE_REQUIRED: tuple[str, ...] = (
    "Economy",
    "Law Name",
    "Last Amended",
    "Indicator ID",
    "Article / Section",
    "Discovery Tag",
    "Verbatim Snippet",
    "Source URL",
)

# The Discovery Tag column (G10:G109) is dropdown-enforced to exactly these values.
TEMPLATE_DISCOVERY_TAGS: tuple[str, ...] = ("NEW", "KNOWN")


def test_official_columns_pinned_to_template_transcription() -> None:
    """Byte-exact, template-free pin: catches renames ('Article / §' vs 'Article /
    Section'), reordering, added/dropped columns and lookalike unicode on any clone."""
    assert OFFICIAL_COLUMNS == TEMPLATE_HEADERS
    for got, want in zip(OFFICIAL_COLUMNS, TEMPLATE_HEADERS, strict=True):
        assert got.encode("utf-8") == want.encode("utf-8")


def test_required_columns_are_all_emitted() -> None:
    assert set(TEMPLATE_REQUIRED) <= set(OFFICIAL_COLUMNS)


def test_discovery_tag_values_pinned_to_template_dropdown() -> None:
    assert tuple(tag.value for tag in DiscoveryTag) == TEMPLATE_DISCOVERY_TAGS


# ---------------------------------------------------------------------------
# xlsx-backed cross-checks — run only where the untracked organiser template
# exists (it is never committed), so a fresh CI clone skips them cleanly.
# ---------------------------------------------------------------------------


def _output_data_sheet() -> Any:
    openpyxl = pytest.importorskip("openpyxl")
    path = find_repo_root() / "Round 1 Submission Templates" / "OUTPUT_TEMPLATE_31MAY.xlsx"
    if not path.exists():
        pytest.skip("official template xlsx not present (untracked organiser file)")
    return openpyxl.load_workbook(path)["Output Data"]


def test_template_xlsx_headers_equal_official_columns() -> None:
    ws = _output_data_sheet()
    header = tuple(cell.value for cell in ws[4] if cell.value is not None)
    assert header == OFFICIAL_COLUMNS


def test_template_xlsx_required_flags_match_transcription() -> None:
    ws = _output_data_sheet()
    flags = tuple(cell.value for cell in ws[3])
    required = tuple(h for h, f in zip(TEMPLATE_HEADERS, flags, strict=True) if f == "REQUIRED")
    assert required == TEMPLATE_REQUIRED


def test_template_xlsx_discovery_tag_dropdown_matches_enum() -> None:
    ws = _output_data_sheet()
    tag_col = OFFICIAL_COLUMNS.index("Discovery Tag")  # 0-based -> column G
    lists = [dv for dv in ws.data_validations.dataValidation if dv.type == "list"]
    dropdown = next(
        dv for dv in lists if any(rng.min_col == tag_col + 1 for rng in dv.sqref.ranges)
    )
    assert dropdown.formula1 == '"' + ",".join(TEMPLATE_DISCOVERY_TAGS) + '"'
