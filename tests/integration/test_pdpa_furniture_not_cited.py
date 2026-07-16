"""Regression: the real cached SSO PDPA must not offer page furniture as a citation.

A live Gemini run over this exact PDF put 23 of 30 SG_P7 rows onto page furniture,
quoting running headers and footers as `verbatim_excerpt` — legal evidence for a UN
judge that is really just the page's letterhead:

    Section 10 | "Personal Data Protection Act 2012"                    <- header
    Section 16 | "Personal Data Protection Act 2012 17 2020 Ed.
                  Informal Consolidation - version in force from ..."   <- footer

These tests run the real RoutingExtractor over the real cached bytes (no network),
and assert the furniture cannot reach a chunk in the first place, so no prompt can
quote it.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

_CACHE = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "cache"
    / "crawl"
    / "2ed90b020f894cf038a1d7d8077c5752.json"
)


@pytest.fixture(scope="module")
def pdpa_doc():
    pytest.importorskip("fitz")  # PyMuPDF (extra: extract)
    if not _CACHE.exists():
        pytest.skip("offline SSO crawl cache not present")
    from ardea.adapters.extract import RoutingExtractor
    from ardea.ports import RawContent

    entry = json.loads(_CACHE.read_text(encoding="utf-8"))
    raw = RawContent(
        url=entry["url"],
        content_type="application/pdf",
        data=base64.b64decode(entry["data"]),
    )
    return RoutingExtractor(ocr=None).extract(raw, "SG")


def test_pdpa_running_header_no_longer_recurs(pdpa_doc) -> None:
    """The Section 10 row: the running header quoted as a provision.

    The header is asserted as PRINTED — two stacked lines — because the act's name
    also occurs legitimately in running prose ("Personal Data Protection
    Commission"), which must survive. On the old code the stacked form appeared 121
    times: once per page of a 124-page act. Exactly one may remain."""
    from ardea.adapters.extract import RoutingExtractor

    assert pdpa_doc.page_count == 124  # the real 124-page act, not a stub
    assert len(RoutingExtractor(ocr=None).chunk(pdpa_doc)) > 100  # it really was chunked

    assert pdpa_doc.text.count("Personal Data Protection\nAct 2012") == 1
    # ...and that one is not furniture at all: it is a Legislative History entry
    # ("6. 2020 Revised Edition - Personal Data Protection / Act 2012 / Operation :
    # 31 December 2021") wrapped across lines in the middle of page 123, where the
    # edge walk cannot reach it and must not.
    assert "Personal Data Protection\nAct 2012\nOperation" in pdpa_doc.text
    # The act's name still appears everywhere the law really says it (was 131).
    assert pdpa_doc.text.count("Personal Data Protection") == 11


def test_pdpa_page_footer_reaches_no_chunk(pdpa_doc) -> None:
    """The Section 16 row: the "Informal Consolidation" footer quoted as a provision."""
    from ardea.adapters.extract import RoutingExtractor

    chunks = RoutingExtractor(ocr=None).chunk(pdpa_doc)
    for furniture in ("Informal Consolidation", "2020 Ed."):
        offenders = [c.article_ref for c in chunks if furniture in c.text]
        assert offenders == [], f"{furniture!r} still citable from {len(offenders)} chunks"


def test_pdpa_running_header_reaches_no_chunk(pdpa_doc) -> None:
    """The Section 10 row, at the level that actually matters: no chunk may carry the
    stacked running header, because a chunk is what a prompt can quote from.

    Asserted as PRINTED — two stacked lines — because the act's name also occurs in
    running prose ("Personal Data Protection Commission"), which must survive. The one
    legitimate stacked occurrence is a Legislative History entry mid-page 123, which
    the edge walk cannot reach; it is not in a chunk the header could be cited from as
    a provision, so any chunk containing it must also contain its "Operation :" tail.
    """
    from ardea.adapters.extract import RoutingExtractor

    chunks = RoutingExtractor(ocr=None).chunk(pdpa_doc)
    offenders = [
        c.article_ref
        for c in chunks
        if "Personal Data Protection\nAct 2012" in c.text
        and "Personal Data Protection\nAct 2012\nOperation" not in c.text
    ]
    assert offenders == [], f"running header still citable from {len(offenders)} chunks"


def test_pdpa_real_provisions_and_annotations_survive(pdpa_doc) -> None:
    """The Section 13 row was REAL law and must be untouched, as must the amendment
    annotations, which recur at a page edge on ~26% of pages."""
    assert "An organisation must not, on or after 2 July 2014" in pdpa_doc.text
    assert pdpa_doc.text.count("[40/2020]") > 100  # amendment annotations: real content
    assert pdpa_doc.text.count("[22/2016]") > 10
    assert pdpa_doc.title == "Personal Data Protection Act 2012"


def test_pdpa_page_offsets_still_map_to_true_pages(pdpa_doc) -> None:
    """THE hard constraint. Stripping lines without recomputing offsets would leave
    every "page N" locator silently lying. Rebuild the per-page text independently
    and prove each page still starts exactly where page_offsets claims it does."""
    import fitz

    from ardea.adapters.extract import _normalise_whitespace, _strip_page_furniture

    pdf = fitz.open(stream=pdpa_doc_bytes(), filetype="pdf")
    pages = [p.get_text("text") for p in pdf]
    pdf.close()
    expected = [_normalise_whitespace(p) for p in _strip_page_furniture(pages)]

    assert pdpa_doc.page_offsets is not None
    assert len(pdpa_doc.page_offsets) == len(expected) == 124
    for i, page_text in enumerate(expected):
        if not page_text:
            continue
        start = pdpa_doc.page_offsets[i]
        assert pdpa_doc.text[start : start + len(page_text)] == page_text, f"page {i + 1} moved"

    # ...and end-to-end: a line unique to one page resolves to that page.
    checked = 0
    for i, page_text in enumerate(expected):
        for line in page_text.splitlines():
            line = line.strip()
            if len(line) > 45 and pdpa_doc.text.count(line) == 1:
                assert pdpa_doc.page_for_offset(pdpa_doc.text.index(line)) == i + 1
                checked += 1
                break
    assert checked > 100  # the check actually exercised the whole document


def pdpa_doc_bytes() -> bytes:
    return base64.b64decode(json.loads(_CACHE.read_text(encoding="utf-8"))["data"])
