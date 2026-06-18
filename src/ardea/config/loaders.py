"""Loaders for the static YAML config files and the known-provisions registry."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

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
    """Load the sample-kit 'known' provisions for a country, if present."""
    path = data_dir(override_dir) / "known_provisions" / f"{country.upper()}.yaml"
    if not path.is_file():
        return KnownProvisionIndex([])
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = raw.get("provisions", []) if isinstance(raw, dict) else []
    return KnownProvisionIndex(entries)
