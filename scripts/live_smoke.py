#!/usr/bin/env python
"""Live smoke test — crawl the real SG/AU/MY government portals end-to-end.

This hits LIVE external services and is deliberately NOT part of the offline test
suite or CI: government portals change, rate-limit, and render with JavaScript, so
the crawl is non-deterministic. Use it for the live demo / manual verification of
issue #15.

Preconditions
-------------
    pip install -e ".[extract,crawl,ocr]"
    playwright install --with-deps chromium
    # a running SearXNG with the JSON API enabled (see infra/), e.g.
    docker compose -f infra/docker-compose.yml up -d searxng

Run
---
    ARDEA_CRAWLER=playwright ARDEA_SEARCH=searxng SEARXNG_URL=http://localhost:8888 \
        python scripts/live_smoke.py --countries SG,AU,MY --pillar 6

Exit code is non-zero if any economy fails to produce citation-verified rows, so
this doubles as a manual gate.
"""

from __future__ import annotations

import argparse
import sys

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.models import Pillar
from ardea.pipeline import run_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--countries", default="SG,AU,MY")
    parser.add_argument("--pillar", type=int, default=6, choices=(6, 7))
    args = parser.parse_args()

    settings = get_settings()
    if settings.crawler != "playwright" or settings.search != "searxng":
        print(
            "WARNING: for a real live run set ARDEA_CRAWLER=playwright and "
            f"ARDEA_SEARCH=searxng (currently crawler={settings.crawler!r}, "
            f"search={settings.search!r}) — falling back to the offline fixtures.",
            file=sys.stderr,
        )

    countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    ok = True
    for code in countries:
        try:
            result = run_pipeline(build_container(settings), code, Pillar(args.pillar))
        except Exception as exc:  # any live failure — report and keep going
            print(f"[{code}] FAILED: {type(exc).__name__}: {exc}")
            ok = False
            continue

        exported = [v for v in result.verified if v.status.value != "rejected"]
        fidelity = sum(1 for v in exported if v.verbatim_ok) / len(exported) if exported else 1.0
        new = sum(1 for r in result.rows if r.discovery_tag.value == "NEW")
        print(
            f"[{code}] P{args.pillar}: {len(result.rows)} rows | {new} NEW | "
            f"{len(result.sources)} sources | citation fidelity {fidelity:.0%}"
        )
        if not result.rows or fidelity < 1.0:
            ok = False

    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
