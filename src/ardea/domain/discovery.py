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


def _norm_law(law: str) -> str:
    """Canonicalise a law/title for matching: lowercase, drop punctuation, collapse
    whitespace. Keeps year tokens (they disambiguate Acts)."""
    s = re.sub(r"[^\w\s]", " ", law.lower())
    return re.sub(r"\s+", " ", s).strip()


def _key(country: str, law: str, article_ref: str) -> str:
    law_norm = re.sub(r"\s+", " ", law.strip().lower())
    return f"{country.strip().upper()}|{law_norm}|{normalize_article_ref(article_ref)}"


class KnownProvisionIndex:
    """Index of "known" provisions for NEW/KNOWN tagging.

    KNOWN/NEW is decided at ARTICLE level against the Round-1-DB-derived sample-kit
    registry (``data/known_provisions/<C>.yaml``): a provision matches an exact
    ``(law, article)`` entry, else it is NEW — so a genuinely new article of an
    already-surveyed law still counts as NEW (the heavily-scored differentiator).

    Separately, ``known_laws`` (from the Round 1 Database legal inventory) carries
    each surveyed law's official source URL, so the engine can REUSE the official
    URL for a law it rediscovers (``urls_for``) — enrichment that never changes
    the NEW/KNOWN tag.
    """

    def __init__(
        self,
        entries: list[dict[str, str]] | None = None,
        known_laws: list[dict[str, str]] | None = None,
    ):
        self._keys: set[str] = set()
        for e in entries or []:
            self._keys.add(_key(e.get("country", ""), e.get("law", ""), e.get("article", "")))
        # country -> [(normalised law name, official URL)] for source reuse.
        self._law_urls: dict[str, list[tuple[str, str]]] = {}
        for kl in known_laws or []:
            cc = kl.get("country", "").strip().upper()
            law_norm = _norm_law(kl.get("law", ""))
            url = (kl.get("url") or "").strip()
            if cc and law_norm and url:
                self._law_urls.setdefault(cc, []).append((law_norm, url))

    def __len__(self) -> int:
        return len(self._keys)

    def classify(self, country: str, law_name: str, article_ref: str) -> DiscoveryTag:
        if _key(country, law_name, article_ref) in self._keys:
            return DiscoveryTag.KNOWN
        return DiscoveryTag.NEW

    def urls_for(self, country: str, law_name: str) -> list[str]:
        """Official source URLs recorded for a surveyed law (Round 1 DB), for reuse.

        Matches the law name tolerantly ("...Act" vs "...Act 2012"); empty when the
        (untracked) inventory is absent or the law was not previously surveyed."""
        ln = _norm_law(law_name)
        if not ln:
            return []
        out: list[str] = []
        for law_norm, url in self._law_urls.get(country.strip().upper(), []):
            # Anchored prefix match (not bare substring) so "...Act" vs "...Act 2012"
            # still matches but two distinct laws never cross-attach URLs.
            matches = ln == law_norm or (
                len(min(ln, law_norm, key=len)) >= 8
                and (ln.startswith(law_norm) or law_norm.startswith(ln))
            )
            if matches and url not in out:
                out.append(url)
        return out
