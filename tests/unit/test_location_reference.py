"""HTML deep-link location references (issue #18).

Two layers: the extractor parses ``section number -> element id`` from raw HTML,
and the runner turns that into the Slide-15 Location Reference — ``path#anchor``
for HTML, ``page N`` for PDFs, and an honest ``path · Section N`` fallback when a
section has no anchor.
"""

from __future__ import annotations

from ardea.adapters.extract import RoutingExtractor
from ardea.domain.models import Document, DocumentType, SourceSpan
from ardea.pipeline.runner import _location_reference


def _span(article_ref: str, page: int | None = None) -> SourceSpan:
    return SourceSpan(
        article_ref=article_ref, char_start=0, char_end=1, verbatim_excerpt="x", page=page
    )


def test_html_anchors_map_section_number_to_id() -> None:
    html = """<body>
      <h2 id="part3">Part III — General Provisions</h2>
      <p id="pr26">26.—(1) An organisation shall not transfer personal data.</p>
      <p id="seksyen-129">129.—(1) A data user shall not transfer.</p>
      <p id="sec16C">16C.—(1) Acts of overseas recipients.</p>
      <p>27. A plain section with no id is not anchored.</p>
      <p data-id="trap">5. A data-id attribute must not be captured as an anchor.</p>
    </body>"""
    anchors = RoutingExtractor()._html_anchors(html)
    assert anchors == {"26": "pr26", "129": "seksyen-129", "16C": "sec16C"}
    # heading text not starting with a section number is ignored, and data-id is not an anchor
    assert "trap" not in anchors.values()
    assert "5" not in anchors


def test_html_anchors_first_id_per_section_wins() -> None:
    # A multi-paragraph section is anchored on its first id'd paragraph only.
    html = '<p id="pr26">26.—(1) first.</p><p id="pr26b">26.—(2) second.</p>'
    assert RoutingExtractor()._html_anchors(html) == {"26": "pr26"}


def test_location_reference_html_uses_real_anchor() -> None:
    doc = Document(
        id="d",
        country="SG",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        doc_type=DocumentType.HTML,
        text="x",
        anchors={"26": "pr26"},
    )
    assert _location_reference(doc, _span("Section 26")) == "/Act/PDPA2012#pr26"


def test_location_reference_html_falls_back_to_path_and_section() -> None:
    # No anchor for this section -> honest path + section label, never a fake "#".
    doc = Document(
        id="d",
        country="MY",
        source_url="https://lom.agc.gov.my/akta/Act709",
        doc_type=DocumentType.HTML,
        text="x",
        anchors={},
    )
    assert _location_reference(doc, _span("Section 99")) == "/akta/Act709 · Section 99"


def test_location_reference_pdf_keeps_page() -> None:
    doc = Document(
        id="d",
        country="SG",
        source_url="https://sso.agc.gov.sg/SL/scan.pdf",
        doc_type=DocumentType.PDF_SCANNED,
        text="x",
        page_count=1,
    )
    assert _location_reference(doc, _span("Section 3", page=1)) == "page 1"
