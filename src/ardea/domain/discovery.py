"""Discovery tagging — NEW vs KNOWN.

NEW provisions (found beyond the sample kit) are worth 20 of the 40 Substantive
Accuracy points, so this distinction is scored heavily. A provision is KNOWN
only if it matches an entry in the sample-kit "known provisions" registry; any
provision ARDEA surfaces independently is NEW.

The known registry is loaded from ``data/known_provisions/<COUNTRY>.yaml`` (see
the loader in :mod:`ardea.config`). Until the organizers' exact "known" list is
in hand (open item in the plan), an empty registry simply tags everything NEW.
"""

from __future__ import annotations

import re

from ardea.domain.models import DiscoveryTag


def normalize_article_ref(ref: str) -> str:
    """Canonicalise an article reference for robust matching.

    "Section 26(2)" / "s. 26(2)" / "Art 26 (2)" -> "26(2)".
    """
    ref = ref.lower()
    ref = re.sub(r"\b(section|sec|s|article|art|reg|regulation|para|paragraph)\b\.?", " ", ref)
    ref = re.sub(r"\s+", "", ref)
    return ref


def _key(country: str, law: str, article_ref: str) -> str:
    law_norm = re.sub(r"\s+", " ", law.strip().lower())
    return f"{country.strip().upper()}|{law_norm}|{normalize_article_ref(article_ref)}"


class KnownProvisionIndex:
    """Index of sample-kit "known" provisions, for NEW/KNOWN tagging."""

    def __init__(self, entries: list[dict[str, str]] | None = None):
        self._keys: set[str] = set()
        for e in entries or []:
            self._keys.add(_key(e.get("country", ""), e.get("law", ""), e.get("article", "")))

    def __len__(self) -> int:
        return len(self._keys)

    def classify(self, country: str, law_name: str, article_ref: str) -> DiscoveryTag:
        if _key(country, law_name, article_ref) in self._keys:
            return DiscoveryTag.KNOWN
        return DiscoveryTag.NEW
