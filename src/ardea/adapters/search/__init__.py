"""Search adapters (L1 discovery).

* ``SeedSearch``   — offline: returns the authoritative seed URLs from
                     ``authorities.yaml`` (also used to bootstrap the agent).
* ``SearxngSearch``— live: queries a self-hosted SearXNG metasearch instance.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from ardea.domain.models import AuthorityStatus, Binding, DiscoveredSource


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower()


class SeedSearch:
    """SearchPort backed by the per-country authority registry (offline-safe)."""

    def __init__(self, authorities: dict[str, Any]):
        self._authorities = authorities

    def seeds(self, country: str) -> list[DiscoveredSource]:
        entry = self._authorities.get("countries", {}).get(country.upper())
        if not entry:
            return []
        out: list[DiscoveredSource] = []
        for seed in entry.get("seeds", []):
            url = seed["url"]
            out.append(
                DiscoveredSource(
                    url=url,
                    domain=_domain(url),
                    country=country.upper(),
                    authority_status=AuthorityStatus.AUTHORITATIVE,
                    binding=Binding.BINDING if seed.get("binding") else Binding.GUIDANCE,
                    kind=seed.get("kind", "unknown"),
                    discovered_via="seed",
                )
            )
        return out

    def search(self, query: str, country: str, limit: int = 10) -> list[str]:
        # Offline search degrades to the seed URLs (no network).
        return [s.url for s in self.seeds(country)][:limit]


class SearxngSearch:
    """SearchPort backed by a live SearXNG instance (JSON API)."""

    def __init__(self, base_url: str, authorities: dict[str, Any]):
        self._base_url = base_url.rstrip("/")
        self._seed = SeedSearch(authorities)

    def seeds(self, country: str) -> list[DiscoveredSource]:
        return self._seed.seeds(country)

    def search(self, query: str, country: str, limit: int = 10) -> list[str]:
        import httpx  # core dep

        params = {"q": query, "format": "json", "language": "en"}
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(f"{self._base_url}/search", params=params)
            resp.raise_for_status()
            data = resp.json()
        urls = [r["url"] for r in data.get("results", []) if r.get("url")]
        return urls[:limit]
