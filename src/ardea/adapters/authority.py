"""Authority gate — the AuthorityPort.

Judges every discovered URL against the registry in ``authorities.yaml`` before
ingestion: a URL is AUTHORITATIVE only if its host ends with a recognised
government TLD suffix *or* matches a known per-country domain; everything else
is QUARANTINED with a logged reason. Seeds also carry a binding/guidance tag so
the mapper never cites a non-binding ministry guideline as primary authority.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from ardea.domain.models import AuthorityStatus, Binding
from ardea.ports import AuthorityVerdict


def _normalize(url: str) -> str:
    """Scheme-insensitive, trailing-slash-insensitive URL key for exact matching."""
    parsed = urlparse(url.strip().lower())
    return f"{parsed.netloc}{parsed.path.rstrip('/')}?{parsed.query}".rstrip("?")


class AuthorityGate:
    """AuthorityPort backed by the static authority registry."""

    def __init__(self, authorities: dict[str, Any]):
        self._suffixes: list[str] = list(authorities.get("authoritative_tld_suffixes", []))
        self._countries: dict[str, Any] = authorities.get("countries", {})

    def judge(self, url: str, country: str) -> AuthorityVerdict:
        host = urlparse(url).netloc.lower().split(":")[0]
        if not host:
            return AuthorityVerdict(
                status=AuthorityStatus.QUARANTINED,
                binding=Binding.UNKNOWN,
                reason="no_host",
            )

        entry = self._countries.get(country.upper(), {})
        known_domains: list[str] = [d.lower() for d in entry.get("domains", [])]
        seeds = entry.get("seeds", [])

        # An EXACT seed-URL match carries its own binding tag and wins outright — a
        # specific binding statute URL (e.g. a sectoral regulation) must not be
        # shadowed by a broader, non-binding host seed for the same domain (e.g. a
        # ministry portal marked guidance) that happens to appear earlier.
        for seed in seeds:
            if _normalize(seed["url"]) == _normalize(url):
                return AuthorityVerdict(
                    status=AuthorityStatus.AUTHORITATIVE,
                    binding=Binding.BINDING if seed.get("binding") else Binding.GUIDANCE,
                    kind=seed.get("kind", "unknown"),
                    reason="matched_seed_url",
                )

        # Per-country known domains carry the strongest signal, incl. binding tag.
        for seed in seeds:
            seed_host = urlparse(seed["url"]).netloc.lower()
            if host == seed_host or host.endswith("." + seed_host):
                return AuthorityVerdict(
                    status=AuthorityStatus.AUTHORITATIVE,
                    binding=Binding.BINDING if seed.get("binding") else Binding.GUIDANCE,
                    kind=seed.get("kind", "unknown"),
                    reason="matched_seed_domain",
                )

        if any(host == d or host.endswith("." + d) for d in known_domains):
            return AuthorityVerdict(
                status=AuthorityStatus.AUTHORITATIVE,
                binding=Binding.BINDING,
                reason="matched_country_domain",
            )

        if any(host.endswith(sfx) for sfx in self._suffixes):
            return AuthorityVerdict(
                status=AuthorityStatus.AUTHORITATIVE,
                binding=Binding.UNKNOWN,
                reason="matched_gov_tld",
            )

        return AuthorityVerdict(
            status=AuthorityStatus.QUARANTINED,
            binding=Binding.UNKNOWN,
            reason=f"non_government_domain:{host}",
        )
