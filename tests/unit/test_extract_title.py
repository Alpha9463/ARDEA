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


def test_pdf_cover_title_skips_publisher_banner_and_joins_wrapped_lines() -> None:
    """SSO print copies open with a banner, and wrap the act title across lines.

    Taking "the first long line" yields "THE STATUTES OF THE REPUBLIC OF SINGAPORE",
    which then breaks NEW/KNOWN matching (keyed on the law name) and makes every
    rediscovered provision tag NEW — silently over-claiming the 20-pt differentiator.
    """
    cover = (
        "THE STATUTES OF THE REPUBLIC OF SINGAPORE\n\n"
        "PERSONAL DATA PROTECTION\n"
        "ACT 2012\n"
        "2020 REVISED EDITION\n"
        "This revised edition incorporates all amendments up to and\n"
        "including 1 December 2021 and comes into operation on 31 December 2021.\n"
        "Prepared and Published by\n"
        "THE LAW REVISION COMMISSION\n"
        "UNDER THE AUTHORITY OF\n"
        "THE REVISED EDITION OF THE LAWS ACT 1983\n"
    )
    assert RoutingExtractor()._cover_title(cover) == "Personal Data Protection Act 2012"


def test_pdf_cover_title_is_not_fooled_by_the_publishing_authority_act() -> None:
    """ "THE REVISED EDITION OF THE LAWS ACT 1983" is the authority the copy is
    published under — not this statute's name. It must never win."""
    cover = (
        "THE STATUTES OF THE REPUBLIC OF SINGAPORE\n"
        "COMPANIES\n"
        "ACT 1967\n"
        "UNDER THE AUTHORITY OF\n"
        "THE REVISED EDITION OF THE LAWS ACT 1983\n"
    )
    assert RoutingExtractor()._cover_title(cover) == "Companies Act 1967"


def test_pdf_cover_title_returns_none_rather_than_guessing() -> None:
    assert RoutingExtractor()._cover_title("Some preamble with no instrument word") is None


def test_cover_last_amended_only_trusts_an_explicit_amendment_statement() -> None:
    """A blank Last Amended is neutral; a wrong one misleads. Only an explicit
    statement about AMENDMENTS counts — not a commencement or print date."""
    e = RoutingExtractor()
    assert (
        e._cover_last_amended("incorporates all amendments up to and\nincluding 1 December 2021")
        == "2021"
    )
    assert e._cover_last_amended("Includes amendments up to: Act No. 31, 2024") == "2024"
    assert e._cover_last_amended("last amended in December 2019") == "2019"
    # A commencement date is NOT an amendment date.
    assert e._cover_last_amended("comes into operation on 31 December 2021") is None
    # A bare year on the cover is not a claim about amendments.
    assert e._cover_last_amended("AN ACT 2012\nSome preamble printed 2019") is None
    assert e._cover_last_amended("") is None
