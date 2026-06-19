"""HTML title extraction prefers the statute's short title.

The Law Name in the submission output (and the key for NEW/KNOWN matching) must be
the act's short title, not its long preamble — and must be stable whether or not
the optional `trafilatura` extractor is installed.
"""

from __future__ import annotations

from ardea.adapters.extract import RoutingExtractor
from ardea.ports import RawContent


def _title(html: str) -> str:
    raw = RawContent(url="https://sso.agc.gov.sg/Act/PDPA2012", content_type="text/html", text=html)
    return RoutingExtractor().extract(raw, "SG").title


def test_prefers_h1_short_title_over_preamble() -> None:
    html = (
        "<html><head><title>Personal Data Protection Act 2012 — Singapore Statutes Online"
        "</title></head><body><h1>Personal Data Protection Act 2012</h1>"
        "<p>An Act to govern the collection, use and disclosure of personal data.</p></body></html>"
    )
    assert _title(html) == "Personal Data Protection Act 2012"


def test_falls_back_to_title_tag_and_strips_portal_suffix() -> None:
    html = (
        "<html><head><title>Companies Act 1967 — Singapore Statutes Online</title></head>"
        "<body><p>An Act relating to companies.</p></body></html>"
    )
    assert _title(html) == "Companies Act 1967"
