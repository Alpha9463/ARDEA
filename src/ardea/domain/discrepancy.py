"""Baseline error-checking — audit the organisers' Round-1 legal inventory.

The Malaysia task is worth double (20 pts) because it demands **error-checking AND
new data collection**. New collection is what the discovery pipeline already does;
this module supplies the missing half: it audits the organisers' own Round-1
inventory for citation-quality errors a reviewer should fix.

The load-bearing, verifiable error class is a **non-official source**: the baseline
cites a statute on a host that is not a government domain at all — a university
mirror (``mohre.um.edu.my``), a law-firm blog (``lokekinggoh.com``), an NGO archive
(``cyrilla.org``) — instead of the official gazette/portal. We reuse the very same
:class:`~ardea.ports.AuthorityPort` gate the crawler trusts, so a legitimate
government sub-agency (e.g. ``bnm.gov.my``, ``hasil.gov.my``) is NOT falsely
flagged — only genuinely non-government hosts are.

Pure domain logic: it takes the inventory rows + an authority-judging callable, and
returns findings. No I/O.
"""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlparse

from ardea.domain.models import AuthorityStatus, BaselineDiscrepancy
from ardea.ports import AuthorityVerdict


def check_baseline_sources(
    country: str,
    inventory: list[dict[str, str]],
    judge: Callable[[str, str], AuthorityVerdict],
    *,
    suggested_official_source: str = "",
) -> list[BaselineDiscrepancy]:
    """Findings for baseline rows citing a non-government host or no URL at all.

    ``inventory`` is the economy's Round-1 legal-inventory rows
    (``{law, url, ...}``); ``judge`` is ``AuthorityPort.judge``. Deduped by
    (law, host) so a law cited from the same bad mirror many times yields one row.
    ``suggested_official_source`` (the economy's official legislation portal) is
    surfaced as the fix. Returns findings sorted by law for a stable artifact."""
    seen: set[tuple[str, str]] = set()
    findings: list[BaselineDiscrepancy] = []
    for entry in inventory:
        law = (entry.get("law") or "").strip()
        url = (entry.get("url") or "").strip()
        if not law:
            continue
        host = urlparse(url).netloc.lower().split(":")[0] if url else ""
        key = (law.lower(), host)
        if key in seen:
            continue
        seen.add(key)

        if not url:
            findings.append(
                BaselineDiscrepancy(
                    economy=country.upper(),
                    law=law,
                    issue="missing_source_url",
                    detail="Baseline row cites no source URL.",
                    suggested_official_source=suggested_official_source,
                )
            )
            continue

        verdict = judge(url, country)
        if verdict.status is AuthorityStatus.QUARANTINED:
            findings.append(
                BaselineDiscrepancy(
                    economy=country.upper(),
                    law=law,
                    issue="non_official_source",
                    baseline_url=url,
                    baseline_host=host,
                    detail=(
                        f"Baseline cites this law on a non-government host "
                        f"({host or 'unknown'}); use the official portal instead."
                    ),
                    suggested_official_source=suggested_official_source,
                )
            )
    findings.sort(key=lambda f: (f.issue, f.law.lower()))
    return findings
