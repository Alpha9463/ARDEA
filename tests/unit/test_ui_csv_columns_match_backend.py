"""The UI's CSV column mirrors must not drift from the backend schema.

The web UI rebuilds the official + extended CSVs client-side (ui/src/App.tsx), so
its hand-maintained OFFICIAL_COLS / EXTENDED_COLS arrays have to stay byte-for-byte
equal to the Python OFFICIAL_COLUMNS / OUTPUT_COLUMNS — the single source of truth.
Without this guard a backend column change could silently desync the downloaded
submission from the official template.
"""

from __future__ import annotations

import re

from ardea.config import find_repo_root
from ardea.domain.absence import ABSENCE_SERVED_BY
from ardea.domain.models import OFFICIAL_COLUMNS, OUTPUT_COLUMNS


def _ts_string_array(source: str, name: str) -> tuple[str, ...]:
    """Extract a ``const <name> = [ "a", "b", ... ];`` string array from TS source."""
    m = re.search(rf"const\s+{name}\s*=\s*\[(.*?)\]", source, re.S)
    assert m, f"{name} array not found in App.tsx"
    return tuple(re.findall(r'"([^"]*)"', m.group(1)))


def test_ui_csv_columns_match_backend_schema() -> None:
    app_tsx = (find_repo_root() / "ui" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert _ts_string_array(app_tsx, "OFFICIAL_COLS") == OFFICIAL_COLUMNS
    assert _ts_string_array(app_tsx, "EXTENDED_COLS") == OUTPUT_COLUMNS


def test_ui_absence_sentinel_matches_backend_constant() -> None:
    """Drift guard (#49): the UI recall filter hardcodes the absence sentinel across
    the Python↔TS boundary (no shared codegen). If ABSENCE_SERVED_BY is ever renamed
    on the backend, the UI would silently count synthesized absence rows as recall
    hits again — so pin that App.tsx still references the current literal."""
    app_tsx = (find_repo_root() / "ui" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert f'!== "{ABSENCE_SERVED_BY}"' in app_tsx, (
        f"App.tsx must filter recall rows on the current backend sentinel "
        f"{ABSENCE_SERVED_BY!r} (ardea.domain.absence.ABSENCE_SERVED_BY)"
    )
