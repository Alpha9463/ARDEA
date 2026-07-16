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
    """SSO print copies open with a banner and wrap the act title across lines."""
    cover = (
        "THE STATUTES OF THE REPUBLIC OF SINGAPORE\n\n"
        "PERSONAL DATA PROTECTION\n"
        "ACT 2012\n"
        "2020 REVISED EDITION\n"
    )
    assert RoutingExtractor()._cover_title(cover) == "Personal Data Protection Act 2012"


def test_pdf_cover_title_drops_the_bare_act_number_line() -> None:
    """LOM prints the act NUMBER between the banner and the name:

        LAWS OF MALAYSIA / Act 709 / PERSONAL DATA PROTECTION ACT 2010

    Gluing that middle line yields "Act 709 Personal Data Protection Act 2010",
    which misses the known-provisions registry (keyed on the law name) and flips
    a KNOWN provision to NEW — inflating the 20-of-40-point differentiator on
    Malaysia, the hard 20-pt economy, whose PDPA seed is a PDF.
    """
    cover = "LAWS OF MALAYSIA\nAct 709\nPERSONAL DATA PROTECTION ACT 2010\n"
    assert RoutingExtractor()._cover_title(cover) == "Personal Data Protection Act 2010"


def test_pdf_cover_title_survives_reprint_banner_and_page_numbers() -> None:
    e = RoutingExtractor()
    assert (
        e._cover_title("LAWS OF MALAYSIA\nREPRINT\nAct 709\nPERSONAL DATA PROTECTION ACT 2010\n")
        == "Personal Data Protection Act 2010"
    )
    # An OCR'd cover often leads with a bare page number.
    assert (
        e._cover_title("1\nTHE STATUTES OF THE REPUBLIC OF SINGAPORE\nCOMPANIES\nACT 1967\n")
        == "Companies Act 1967"
    )


def test_pdf_cover_title_drops_an_australian_authorised_version_stamp() -> None:
    cover = "Authorised Version C2012C00500 registered 26/06/2012\nMy Health Records Act 2012\n"
    assert RoutingExtractor()._cover_title(cover) == "My Health Records Act 2012"


def test_pdf_cover_title_bails_rather_than_accrete_unrelated_cover_matter() -> None:
    """Better no title (the caller falls back) than a manufactured one."""
    cover = "SOMETHING\nELSE ENTIRELY\nMORE NOISE\nYET MORE\nPERSONAL DATA PROTECTION ACT 2010\n"
    assert RoutingExtractor()._cover_title(cover) is None
    assert RoutingExtractor()._cover_title("Some preamble with no instrument word") is None


def test_smart_case_does_not_mangle_apostrophes_or_connectives() -> None:
    """str.title() gives "Workmen'S" and "Authority Of" — both wrong."""
    e = RoutingExtractor()
    assert e._smart_case("WORKMEN'S COMPENSATION ACT 1952") == "Workmen's Compensation Act 1952"
    assert (
        e._smart_case("MONETARY AUTHORITY OF SINGAPORE ACT 1970")
        == "Monetary Authority of Singapore Act 1970"
    )
    # Already-cased text is left alone.
    assert e._smart_case("Personal Data Protection Act 2012") == "Personal Data Protection Act 2012"
