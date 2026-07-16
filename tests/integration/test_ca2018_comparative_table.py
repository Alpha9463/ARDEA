"""Regression: the real cached SSO Cybersecurity Act 2018 must keep its comparative table.

Page 119 of this act is its COMPARATIVE TABLE — real published content of the 2020
Revised Edition, mapping each 2020 Ed. section to its section in Act 9 of 2018. The
page prints NO page number and NO running head, so nothing spends the edge walk's
budget before it reaches the body. Its raw PyMuPDF tail is

    ['[Omitted as having had effect]', '(13)', '49', '51',
     'Informal Consolidation - version in force from 31/10/2025', '']

where '49' (x=79.8) and '51' (x=258.6) are two CELLS OF ONE ROW at y=475 — the page
BODY; the footer band starts at y~667. An earlier design keyed every all-digit line to
'#', '#' scored 97.5% at a page edge in this document, and so the walk deleted both
cells: the shipped chunk ended at '(13)' and the mapping of 2020 Ed. s.49 to Act 9 of
2018 s.51 was gone from the corpus. A tighter edge window would NOT have saved it —
'51' is adjacent to the footer and dies at any width. The key was the defect.

These tests run the real RoutingExtractor over the real cached bytes (no network).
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
    / "93dc34653ab51a7b69f370b42e022b62.json"
)


def _bytes() -> bytes:
    return base64.b64decode(json.loads(_CACHE.read_text(encoding="utf-8"))["data"])


@pytest.fixture(scope="module")
def ca2018_doc():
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


def test_comparative_table_row_survives_in_the_shipped_text(ca2018_doc) -> None:
    """THE BLOCKER, on the real bytes. The row must reach Document.text intact."""
    assert ca2018_doc.page_count == 119  # the real act, not a stub
    assert "(13)\n49\n51" in ca2018_doc.text


def test_comparative_table_row_survives_into_a_chunk(ca2018_doc) -> None:
    """...and at the level that matters: a chunk is what a prompt can quote from, so
    the row has to survive chunking, not merely extraction."""
    from ardea.adapters.extract import RoutingExtractor

    chunks = RoutingExtractor(ocr=None).chunk(ca2018_doc)
    assert any("(13)\n49\n51" in c.text for c in chunks)


def test_no_body_line_of_page_119_is_deleted(ca2018_doc) -> None:
    """Nothing on that page is lost except the footer. Proven against the raw text
    layer rather than against a list of lines we expect to see."""
    import fitz

    from ardea.adapters.extract import _strip_page_furniture

    pdf = fitz.open(stream=_bytes(), filetype="pdf")
    pages = [p.get_text("text") for p in pdf]
    pdf.close()

    before = [ln for ln in pages[118].split("\n") if ln.strip()]
    after = [ln for ln in _strip_page_furniture(pages)[118].split("\n") if ln.strip()]
    removed = [ln for ln in before if ln not in after]

    assert removed == ["Informal Consolidation – version in force from 31/10/2025"]


def test_ca2018_furniture_still_reaches_no_chunk(ca2018_doc) -> None:
    """The feature still does its job on this act: the footer and the stacked running
    head are gone from every chunk."""
    from ardea.adapters.extract import RoutingExtractor

    chunks = RoutingExtractor(ocr=None).chunk(ca2018_doc)
    offenders = [c.article_ref for c in chunks if "Informal Consolidation" in c.text]
    assert offenders == [], f"footer still citable from {len(offenders)} chunks"
    assert "Cybersecurity Act 2018\n2020 Ed." not in ca2018_doc.text


def test_the_one_surviving_2020_ed_is_the_tables_column_header(ca2018_doc) -> None:
    """'2020 Ed.' is furniture on 118 pages (96.6% at a page edge) and is removed 115
    times — but on page 119 the SAME string is the comparative table's left COLUMN
    HEADING, printed mid-page at y=167 beside 'Act 9 of 2018' at the same y. It is real
    content and must survive.

    Nothing about the string distinguishes the two; only POSITION does, and that is
    brake 3 — furniture is stripped contiguously inward from an edge, so a line behind
    real text is unreachable however often it recurs. A frequency rule without the
    contiguity brake would delete this heading."""
    assert ca2018_doc.text.count("2020 Ed.") == 1
    assert "2020 Ed.\nAct 9 of 2018" in ca2018_doc.text  # the two column headings
    assert ca2018_doc.page_for_offset(ca2018_doc.text.index("2020 Ed.")) == 119


def test_ca2018_page_offsets_still_map_to_true_pages(ca2018_doc) -> None:
    """The hard constraint, on the document whose stripping changed."""
    import fitz

    from ardea.adapters.extract import _normalise_whitespace, _strip_page_furniture

    pdf = fitz.open(stream=_bytes(), filetype="pdf")
    pages = [p.get_text("text") for p in pdf]
    pdf.close()
    expected = [_normalise_whitespace(p) for p in _strip_page_furniture(pages)]

    assert ca2018_doc.page_offsets is not None
    assert len(ca2018_doc.page_offsets) == len(expected) == 119
    for i, page_text in enumerate(expected):
        if not page_text:
            continue
        start = ca2018_doc.page_offsets[i]
        assert ca2018_doc.text[start : start + len(page_text)] == page_text, f"page {i + 1} moved"

    # ...and the comparative-table row resolves to page 119, where it is printed.
    assert ca2018_doc.page_for_offset(ca2018_doc.text.index("(13)\n49\n51")) == 119
