"""Loaders for the static YAML config files and the known-provisions registry."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ardea.domain.commitments import CommitmentSet
from ardea.domain.countries import UnknownCountryError, normalize_country
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.indicators import IndicatorRegistry


def find_repo_root(start: Path | None = None) -> Path:
    """Walk upward to the directory that contains ``configs/indicators.yaml``."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "configs" / "indicators.yaml").is_file():
            return candidate
    # Fallback: two levels up from this file (src/ardea/config -> repo root).
    return Path(__file__).resolve().parents[3]


def config_dir(override: Path | None = None) -> Path:
    return override if override is not None else find_repo_root() / "configs"


def data_dir(override: Path | None = None) -> Path:
    return override if override is not None else find_repo_root() / "data"


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected a mapping at top of {path}, got {type(loaded).__name__}")
    return loaded


@lru_cache(maxsize=8)
def _indicators_config(cfg_dir: Path) -> dict[str, Any]:
    return _read_yaml(cfg_dir / "indicators.yaml")


def load_indicator_registry(
    profile: str | None = None, override_dir: Path | None = None
) -> IndicatorRegistry:
    cfg = _indicators_config(config_dir(override_dir))
    return IndicatorRegistry.from_config(cfg, profile=profile)


def load_authorities(override_dir: Path | None = None) -> dict[str, Any]:
    return _read_yaml(config_dir(override_dir) / "authorities.yaml")


def load_models_config(override_dir: Path | None = None) -> dict[str, Any]:
    return _read_yaml(config_dir(override_dir) / "models.yaml")


def load_known_provisions(country: str, override_dir: Path | None = None) -> KnownProvisionIndex:
    """Known provisions for NEW/KNOWN tagging.

    Combines the bundled sample-kit registry (article-level ``provisions``) with a
    law-level "known laws" list carrying each surveyed law's official source URL
    (for Round-1 URL reuse, ``KnownProvisionIndex.urls_for``). The law-level list
    comes from the organisers' Round 1 Database legal inventory when it is present
    locally (authoritative), and otherwise from the bundled ``known_laws:`` block
    in the YAML — an offline mirror so URL reuse works on a bare clone with no
    network and no organiser files. The inventory is untracked, so its absence is
    normal (e.g. a deployed instance)."""
    path = data_dir(override_dir) / "known_provisions" / f"{country.upper()}.yaml"
    entries: list[dict[str, str]] = []
    yaml_laws: list[dict[str, str]] = []
    code = country.upper()
    if path.is_file():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict):
            entries = raw.get("provisions", []) or []
            for kl in raw.get("known_laws", []) or []:
                if isinstance(kl, dict) and (kl.get("law") or "").strip():
                    yaml_laws.append(
                        {
                            "country": code,
                            "law": str(kl.get("law", "")).strip(),
                            "url": str(kl.get("url", "")).strip(),
                            "timeframe": str(kl.get("timeframe", "")).strip(),
                        }
                    )
    # The Round 1 Database is the single source of truth when present; the bundled
    # YAML known_laws are the fallback (not merged) so a row never cites both the
    # organisers' recorded URL and our canonical mirror for the same law.
    csv_laws = _load_round1_known_laws(country)
    return KnownProvisionIndex(entries, known_laws=csv_laws or yaml_laws)


def load_general_laws(country: str, override_dir: Path | None = None) -> dict[int, dict[str, str]]:
    """Pillar -> governing general law (name + official URL) for ABSENCE rows (#49).

    When an indicator has no qualifying measure, the methodology wants a score-0
    row that still cites the relevant general framework law — not an omitted row.
    Read from the ``general_laws:`` block of ``data/known_provisions/<C>.yaml``;
    empty when the economy has no record (the runner then emits no absence row,
    degrading to the previous omit-the-row behaviour)."""
    path = data_dir(override_dir) / "known_provisions" / f"{country.upper()}.yaml"
    if not path.is_file():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[int, dict[str, str]] = {}
    block = raw.get("general_laws")
    if not isinstance(block, dict):
        # Malformed (e.g. hand-authored as a YAML list, like the adjacent
        # known_laws: block) -> degrade to no absence rows, never crash the run.
        return {}
    for pillar, entry in block.items():
        if not isinstance(entry, dict):
            continue
        law = str(entry.get("law", "")).strip()
        if not law:
            continue
        try:
            key = int(str(pillar))
        except ValueError:
            continue
        out[key] = {"law": law, "url": str(entry.get("url", "")).strip()}
    return out


def load_commitments(country: str, override_dir: Path | None = None) -> CommitmentSet | None:
    """Binding cross-border data-flow commitments for the third-party indicator
    6.5 (P6-I5), from ``data/commitments/<COUNTRY>.yaml``. Returns None when no
    record exists for the economy (degrades to 'no binding agreement -> score 1')."""
    path = data_dir(override_dir) / "commitments" / f"{country.upper()}.yaml"
    if not path.is_file():
        return None
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return None
    return CommitmentSet.model_validate(raw)


def load_round1_inventory(country: str) -> list[dict[str, str]]:
    """PUBLIC: the organisers' Round-1 legal-inventory rows for an economy
    (``{country, law, url, timeframe}``), or ``[]`` when the untracked
    ``Database/`` directory is absent. Used both for Round-1 URL reuse and for the
    baseline-discrepancy audit (error-checking the organiser baseline)."""
    return _load_round1_known_laws(country)


def _load_round1_known_laws(country: str) -> list[dict[str, str]]:
    """Law-level 'known' entries (name + official URL) for an economy from the
    Round 1 Database legal-inventory CSV(s) under ``Database/`` (untracked)."""
    db_dir = find_repo_root() / "Database"
    if not db_dir.is_dir():
        return []
    code = country.strip().upper()
    out: list[dict[str, str]] = []
    for path in sorted(db_dir.glob("*Legal Inventory*.csv")):
        try:
            # utf-8-sig: an Excel "CSV UTF-8" re-export prepends a BOM that would
            # otherwise rename the first column to "﻿country" and silently
            # disable all Round-1 URL reuse.
            with path.open(newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    if _row_country_code(row.get("country", "")) != code:
                        continue
                    law = (row.get("Act.and.or.practice") or "").strip()
                    if law:
                        out.append(
                            {
                                "country": code,
                                "law": law,
                                "url": (row.get("References") or "").strip(),
                                "timeframe": (row.get("Timeframe") or "").strip(),
                            }
                        )
        except (OSError, csv.Error):
            continue
    return out


def _row_country_code(name: str) -> str:
    """Map an inventory country name ('Singapore') to its code ('SG'); '' if unknown."""
    try:
        return normalize_country(name)
    except UnknownCountryError:
        return ""
