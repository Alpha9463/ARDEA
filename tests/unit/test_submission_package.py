"""The committed submission/outputs slices are the actual Deliverable-2 artifact a
judge downloads, but CI's smoke job only validates a freshly generated SG_P6 — a
stale or hand-edited committed slice would ship unchecked. This suite re-validates
every committed official CSV against the template contract on every run.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from eval.assert_schema import validate

# Anchored to this file (not cwd) so the suite always validates the checkout the
# committed package belongs to, even when pytest runs from another directory.
_OUTPUTS = Path(__file__).resolve().parents[2] / "submission" / "outputs"
_SLICES = sorted(
    d / f"{d.name}.csv"
    for d in (_OUTPUTS.iterdir() if _OUTPUTS.is_dir() else [])
    if d.is_dir() and (d / f"{d.name}.csv").is_file()
)
_SLICE_IDS = [p.stem for p in _SLICES]  # a list (not a callable) survives an empty set
# An economy with no qualifying provision legitimately ships a header-only
# official CSV (absence rows live in the extended CSV/JSON).
_ALLOW_EMPTY = {"TL_P6"}

pytestmark = pytest.mark.skipif(not _SLICES, reason="no committed submission package")


@pytest.mark.parametrize("path", _SLICES, ids=_SLICE_IDS)
def test_committed_slice_matches_official_template(path: Path) -> None:
    problems = validate(path, allow_empty=path.stem in _ALLOW_EMPTY)
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("path", _SLICES, ids=_SLICE_IDS)
def test_committed_slice_has_excel_bom(path: Path) -> None:
    # utf-8-sig so a policy judge's Excel renders the header, not mojibake
    assert path.read_bytes()[:3] == b"\xef\xbb\xbf"


@pytest.mark.parametrize("path", _SLICES, ids=_SLICE_IDS)
def test_committed_slice_rationales_within_template_cap(path: Path) -> None:
    # The template marks Mapping Rationale OPTIONAL with "Max 300 chars".
    with path.open(encoding="utf-8-sig") as fh:
        over = [
            row["Indicator ID"]
            for row in csv.DictReader(fh)
            if len(row.get("Mapping Rationale") or "") > 300
        ]
    assert not over, f"rationale over 300 chars on: {over}"
