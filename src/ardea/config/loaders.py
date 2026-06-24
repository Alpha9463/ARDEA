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

    Combines the bundled sample-kit registry (article-level) with the Round 1
    Database legal inventory (law-level, reconciled by economy) when that
    organiser file is present locally. The inventory is untracked, so absence is
    normal (e.g. a deployed instance) and degrades to the sample kit only."""
    path = data_dir(override_dir) / "known_provisions" / f"{country.upper()}.yaml"
    entries: list[dict[str, str]] = []
    if path.is_file():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        entries = raw.get("provisions", []) if isinstance(raw, dict) else []
    return KnownProvisionIndex(entries, known_laws=_load_round1_known_laws(country))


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
