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

from ardea.domain.dates import normalize_era_dates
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
    whitespace. Keeps year tokens (they disambiguate Acts). An EMBEDDED statute-
    number parenthetical — "(Act 709)", "(Act 588)" — is dropped from the MATCH key
    only: the organisers' inventory writes "Personal Data Protection Act (Act 709)
    2010" where the statute titles itself "Personal Data Protection Act 2010", and
    the mismatch silently disabled the Law-Number/Last-Amended backfill for exactly
    the laws that HAVE numbers. parse_law_number still reads the original string."""
    cleaned = re.sub(r"\(\s*act\s+\d{1,3}[a-z]?\s*\)", " ", law.lower())
    s = re.sub(r"[^\w\s]", " ", cleaned)
    return re.sub(r"\s+", " ", s).strip()


def _key(country: str, law: str, article_ref: str) -> str:
    law_norm = re.sub(r"\s+", " ", law.strip().lower())
    return f"{country.strip().upper()}|{law_norm}|{normalize_article_ref(article_ref)}"


# Statute/instrument number forms across the Round-1 economies + the final round.
# The "Act N" branch caps N at 1-3 digits so a 4-digit YEAR in a short title
# ("...Act 2012", "Companies Act 1967") is NOT mistaken for an act number;
# "Act 26 of 2012" (number + year) is matched in full.
# The "Law No." branch absorbs an optional trailing "of YYYY" so a UAE-style
# "(Federal/Decree-)Law No. 26 of 2000" keeps its year: re.search returns the
# leftmost match, and "Law" (inside "Decree-Law"/"Federal Law") sits left of the
# bare "No. N of YYYY" branch, so without the suffix the year would be dropped.
_LAW_NUMBER_RE = re.compile(
    r"\bAct\s+\d{1,3}[A-Za-z]?(?:\s+of\s+\d{4})?\b|\bNo\.?\s*\d+\s+of\s+\d{4}\b|"
    r"\bLaw\s+No\.?\s*[\d/]+(?:\s+of\s+\d{4})?\b|\bP\.?\s*U\.?\s*\(A\)\s*\d+/\d+\b|"
    # Case-sensitive B.E. branch (?-i:...) inside the otherwise case-insensitive
    # pattern: an uppercase "B.E. 2562" is a Thai statute year, but a lowercase
    # "be 2024" is the English word and must not be captured as a law number.
    r"\b(?-i:B\.?E\.?)\s*\d{4}\b",
    re.I,
)
# "last amended in December 2021" / "last amended on 1 February 2021" / "amended 2024".
# Allows an optional "in"/"on", an optional leading day, and a bare year.
_LAST_AMENDED_RE = re.compile(
    r"last amend(?:ed|ment)?(?:\s+(?:in|on))?\s+(?:\d{1,2}\s+)?([A-Za-z]+\s+\d{4}|\d{4})",
    re.I,
)


def parse_law_number(text: str) -> str:
    """Best-effort statute number from a law title (e.g. 'Act 709', 'No. 26 of 2012')."""
    m = _LAW_NUMBER_RE.search(text or "")
    return m.group(0).strip() if m else ""


def parse_last_amended(timeframe: str) -> str:
    """Last-amendment date from a 'Timeframe' string; '' if never amended.

    Buddhist-Era years (Thai sources, #51) are converted to CE and annotated, so a
    Thai 'last amended ... B.E. 2564' reads '2021 (B.E. 2564)' and stays comparable
    with the Gregorian dates of every other economy."""
    normalized = normalize_era_dates(timeframe or "")
    m = _LAST_AMENDED_RE.search(normalized)
    return m.group(1).strip() if m else ""


def _law_matches(ln: str, law_norm: str) -> bool:
    """Anchored prefix match so '...Act' vs '...Act 2012' matches but distinct laws don't."""
    return ln == law_norm or (
        len(min(ln, law_norm, key=len)) >= 8
        and (ln.startswith(law_norm) or law_norm.startswith(ln))
    )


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
        # country -> [(normalised law name, official URL)] for source reuse, and a
        # parallel meta store (last_amended + law_number) parsed from the inventory.
        self._law_urls: dict[str, list[tuple[str, str]]] = {}
        self._law_meta: dict[str, list[tuple[str, dict[str, str]]]] = {}
        for kl in known_laws or []:
            cc = kl.get("country", "").strip().upper()
            law_norm = _norm_law(kl.get("law", ""))
            if not (cc and law_norm):
                continue
            url = (kl.get("url") or "").strip()
            if url:
                self._law_urls.setdefault(cc, []).append((law_norm, url))
            meta = {
                "last_amended": parse_last_amended(kl.get("timeframe", "")),
                "law_number": parse_law_number(kl.get("law", "")),
            }
            if meta["last_amended"] or meta["law_number"]:
                self._law_meta.setdefault(cc, []).append((law_norm, meta))

    def __len__(self) -> int:
        return len(self._keys)

    def classify(self, country: str, law_name: str, article_ref: str) -> DiscoveryTag:
        if _key(country, law_name, article_ref) in self._keys:
            return DiscoveryTag.KNOWN
        return DiscoveryTag.NEW

    def meta_for(self, country: str, law_name: str) -> dict[str, str]:
        """Round-1 inventory metadata (last_amended, law_number) for a surveyed law;
        empty dict when the inventory is absent or the law wasn't surveyed."""
        ln = _norm_law(law_name)
        if not ln:
            return {}
        # Most-specific (longest) surveyed title wins, so a year-suffixed entry
        # ("...Act 2010") beats its bare-title prefix ("...Act") rather than
        # letting inventory insertion order decide which meta backfills the row.
        cands = [
            (law_norm, meta)
            for law_norm, meta in self._law_meta.get(country.strip().upper(), [])
            if _law_matches(ln, law_norm)
        ]
        return max(cands, key=lambda c: len(c[0]))[1] if cands else {}

    def urls_for(self, country: str, law_name: str) -> list[str]:
        """Official source URLs recorded for a surveyed law (Round 1 DB), for reuse.

        Matches the law name tolerantly ("...Act" vs "...Act 2012"); empty when the
        (untracked) inventory is absent or the law was not previously surveyed."""
        ln = _norm_law(law_name)
        if not ln:
            return []
        out: list[str] = []
        for law_norm, url in self._law_urls.get(country.strip().upper(), []):
            if _law_matches(ln, law_norm) and url not in out:
                out.append(url)
        return out
