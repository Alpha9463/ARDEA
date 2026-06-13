"""Indicator registry — loads the RDTII taxonomy from ``configs/indicators.yaml``.

Supports the two conflicting profiles (``guide`` default, ``template``) discussed
in the plan. The registry is the lookup the mapper and scorer use; it never
performs I/O beyond reading the parsed YAML mapping handed to it.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ardea.domain.models import Pillar


class IndicatorSpec(BaseModel):
    """A single RDTII indicator definition + its scoring rubric."""

    code: str  # "P6-I1"
    pillar: Pillar
    name: str
    definition: str
    rdtii_number: str | None = None  # "6.1" (guide profile only)
    scope_notes: str = ""
    weight: float | None = None
    source: str = "regulatory"  # regulatory | third_party
    keywords: list[str] = Field(default_factory=list)
    scoring: dict[str, str] = Field(default_factory=dict)
    precedence_rule: str = ""

    @property
    def is_regulatory(self) -> bool:
        """True if the indicator is mined from statutes (vs third-party data)."""
        return self.source == "regulatory"


class IndicatorRegistry:
    """In-memory index of indicator specs for the active taxonomy profile."""

    def __init__(self, profile: str, specs: list[IndicatorSpec], semantic_threshold: float):
        self.profile = profile
        self.semantic_threshold = semantic_threshold
        self._by_code: dict[str, IndicatorSpec] = {s.code: s for s in specs}

    @classmethod
    def from_config(cls, config: dict[str, Any], profile: str | None = None) -> IndicatorRegistry:
        """Build a registry from the parsed ``indicators.yaml`` mapping."""
        chosen = profile or config.get("default_profile", "guide")
        profiles = config.get("profiles", {})
        if chosen not in profiles:
            raise ValueError(f"Unknown taxonomy profile {chosen!r}; available: {sorted(profiles)}")
        threshold = float(config.get("semantic_threshold", 0.45))
        specs: list[IndicatorSpec] = []
        for pillar_num, pillar_block in profiles[chosen].get("pillars", {}).items():
            pillar = Pillar(int(pillar_num))
            for raw in pillar_block.get("indicators", []):
                specs.append(IndicatorSpec(pillar=pillar, **raw))
        return cls(profile=chosen, specs=specs, semantic_threshold=threshold)

    def all(self) -> list[IndicatorSpec]:
        return list(self._by_code.values())

    def for_pillar(self, pillar: Pillar) -> list[IndicatorSpec]:
        return [s for s in self._by_code.values() if s.pillar is pillar]

    def regulatory_for_pillar(self, pillar: Pillar) -> list[IndicatorSpec]:
        """Indicators the extraction pipeline should mine (excludes third-party)."""
        return [s for s in self.for_pillar(pillar) if s.is_regulatory]

    def get(self, code: str) -> IndicatorSpec | None:
        return self._by_code.get(code)

    def codes(self) -> list[str]:
        return list(self._by_code)
