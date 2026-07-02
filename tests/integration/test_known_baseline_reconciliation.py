"""Reconcile the bundled known-provisions mirrors against the authoritative
Round-1 Database (#41, reconciliation half).

The offline `known_laws:` mirrors in ``data/known_provisions/<C>.yaml`` supply the
official source URL a rediscovered surveyed law reuses (``KnownProvisionIndex.
urls_for``) on a bare clone. They MUST reflect the full Round-1 baseline, not a
hand-picked subset — the acceptance bar for #41. This test enforces that contract
whenever the organisers' (untracked) ``Database/`` files are present:

* **No-phantom** — every law the mirror (and the article-level ``provisions:``)
  names is actually surveyed for that economy under Pillar 6/7 in the DB. Catches
  a curated entry that drifted from the official baseline.
* **Completeness** — every Pillar-6/7 primary statute the DB surveys *that has a
  canonical legislation-portal URL in the inventory* is covered by the mirror,
  modulo a small, documented exclusions set. Catches silent hand-picking: a newly
  surveyed statute with an official URL must be mirrored or explicitly excused.

It SKIPS cleanly on a bare clone / in CI (the ``Database/`` files are untracked
and ``openpyxl`` is an eval-only extra), matching the house rule that organiser-
file-dependent checks are environmental skips, not failures.
"""

from __future__ import annotations

import csv
import re

import pytest
import yaml

from ardea.config.loaders import find_repo_root
from ardea.domain.discovery import _law_matches

openpyxl = pytest.importorskip("openpyxl")

_ROOT = find_repo_root()
_DB_XLSX = _ROOT / "Database" / "ESCAP-RDTII-2.1_ Round 1 Database.xlsx"
_INVENTORY = _ROOT / "Database" / "Singapore, Malaysia, Australia, Legal Inventory.csv"
_SHEETS = {"SG": "Singapore", "AU": "Australia", "MY": "Malaysia"}
_CC_BY_NAME = {v: k for k, v in _SHEETS.items()}
# Canonical primary-legislation portals — where a reusable official URL lives.
_PORTALS = ("sso.agc.gov.sg", "legislation.gov.au", "lom.agc.gov.my")

pytestmark = pytest.mark.skipif(
    not (_DB_XLSX.is_file() and _INVENTORY.is_file()),
    reason="organiser Round-1 Database files are untracked / absent (bare clone, CI)",
)

# Documented exceptions to the completeness contract: a DB-surveyed statute that
# carries a portal URL in the inventory yet is deliberately NOT mirrored. Keyed by
# economy; each entry needs a reason. Empty today — every such statute is mirrored.
_COMPLETENESS_EXCLUSIONS: dict[str, dict[str, str]] = {"SG": {}, "AU": {}, "MY": {}}


def _canon(law: str) -> str:
    """Bridge DB↔YAML law names for matching: drop the '(Act N)' / '(Act A1727)'
    citation the DB embeds and the bare word 'act', so 'Personal Data Protection
    Act (Act 709) 2010' (DB) and 'Personal Data Protection Act 2010' (YAML) collide
    while distinct-year statutes stay distinct."""
    s = re.sub(r"\(act[^)]*\)", " ", law.lower())
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\bact\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _matches(a: str, b: str) -> bool:
    return _law_matches(_canon(a), _canon(b))


def _split_laws(cell: str) -> list[str]:
    """A DB 'Act and/or practice' cell can hold several instruments separated by
    ';' or blank lines."""
    return [p.strip() for p in re.split(r"[;\n]+", cell or "") if p.strip()]


def _db_pillar67_laws(cc: str) -> list[str]:
    """Distinct instrument names the DB sheet surveys under Pillar 6/7. Pillar_ID
    (col 0) is set only on section-header rows, so it is forward-filled to catch
    rows whose Indicator_ID cell is blank (e.g. an extra law under an indicator)."""
    ws = openpyxl.load_workbook(_DB_XLSX, read_only=True, data_only=True)[_SHEETS[cc]]
    laws: dict[str, str] = {}  # canon -> first display name
    pillar = ""
    try:
        for r in ws.iter_rows(values_only=True):
            pid = str(r[0]).strip() if r[0] else ""
            if pid:
                pillar = pid
            iid = str(r[1]).strip() if r[1] else ""
            in_p67 = pillar in ("6", "7") or iid.startswith(("6.", "7."))
            if not in_p67:
                continue
            act = str(r[3]).replace("\xa0", " ").strip() if r[3] else ""
            for law in _split_laws(act):
                c = _canon(law)
                if len(c) >= 5:
                    laws.setdefault(c, law)
    finally:
        ws.parent.close()
    return list(laws.values())


def _inventory_portal_urls(cc: str) -> dict[str, str]:
    """canon(law) -> shortest canonical portal URL, from the one-law-per-row
    inventory CSV (correct per-law URLs, unlike the DB's multi-law cells)."""
    out: dict[str, str] = {}
    with _INVENTORY.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if _CC_BY_NAME.get((row.get("country") or "").strip()) != cc:
                continue
            law = (row.get("Act.and.or.practice") or "").strip()
            url = (row.get("References") or "").strip()
            if not (law and url.startswith("http")):
                continue
            dom = re.sub(r"^https?://", "", url).split("/")[0].lower()
            if not any(dom.endswith(p) for p in _PORTALS):
                continue
            clean = re.split(r"[#?]", url)[0]
            c = _canon(law)
            if c not in out or len(clean) < len(out[c]):
                out[c] = clean
    return out


def _mirror(cc: str) -> dict[str, list[dict[str, str]]]:
    return yaml.safe_load((_ROOT / "data" / "known_provisions" / f"{cc}.yaml").read_text())


@pytest.mark.parametrize("cc", sorted(_SHEETS))
def test_no_phantom_known_laws_or_provisions(cc: str) -> None:
    """Every law the mirror names is genuinely surveyed under Pillar 6/7 in the DB."""
    db_laws = _db_pillar67_laws(cc)
    y = _mirror(cc)
    named = {k["law"] for k in (y.get("known_laws") or [])}
    named |= {p["law"] for p in (y.get("provisions") or [])}
    phantom = [law for law in sorted(named) if not any(_matches(law, d) for d in db_laws)]
    assert not phantom, f"{cc}: mirror names laws not in the Round-1 DB P6/P7 baseline: {phantom}"


@pytest.mark.parametrize("cc", sorted(_SHEETS))
def test_known_laws_complete_vs_inventory(cc: str) -> None:
    """Every P6/P7 statute the DB surveys that has a canonical portal URL is
    covered by the mirror (or explicitly excused) — not a hand-picked subset."""
    portal = _inventory_portal_urls(cc)
    mirror_laws = [k["law"] for k in (_mirror(cc).get("known_laws") or [])]
    excused = _COMPLETENESS_EXCLUSIONS[cc]
    missing: list[str] = []
    for law in _db_pillar67_laws(cc):
        has_url = any(_matches(law, il) for il in portal)  # inventory has an official URL
        if not has_url or any(_matches(law, ex) for ex in excused):
            continue
        if not any(_matches(law, m) for m in mirror_laws):
            missing.append(law)
    assert not missing, (
        f"{cc}: P6/P7 statutes with an official portal URL are absent from the "
        f"known_laws mirror (add them or excuse in _COMPLETENESS_EXCLUSIONS): {missing}"
    )
