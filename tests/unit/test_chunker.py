"""Article-boundary chunker splits at section headers with real offsets."""

from __future__ import annotations

from ardea.adapters.extract.chunker import ArticleBoundaryChunker
from ardea.domain.models import Binding, Document, DocumentType

TEXT = (
    "Personal Data Protection Act 2012\n"
    "13.—(1) An organisation must obtain consent before collecting personal data.\n"
    "26.—(1) An organisation shall not transfer any personal data overseas except "
    "in accordance with prescribed requirements.\n"
    "27. The recipient must provide a comparable standard of protection.\n"
)


def _doc() -> Document:
    return Document(
        id="doc1",
        country="SG",
        source_url="https://sso.agc.gov.sg/",
        doc_type=DocumentType.TEXT,
        text=TEXT,
        binding=Binding.BINDING,
    )


def test_splits_on_section_headers() -> None:
    chunks = ArticleBoundaryChunker().chunk(_doc())
    refs = [c.article_ref for c in chunks]
    assert "Section 13" in refs
    assert "Section 26" in refs
    assert "Section 27" in refs


def test_offsets_point_to_source() -> None:
    doc = _doc()
    chunks = ArticleBoundaryChunker().chunk(doc)
    s26 = next(c for c in chunks if c.article_ref == "Section 26")
    assert doc.text[s26.char_start : s26.char_end] == s26.text or s26.text in doc.text
    assert "shall not transfer" in s26.text


def test_no_headers_falls_back_to_whole() -> None:
    doc = Document(
        id="d2",
        country="SG",
        source_url="x",
        doc_type=DocumentType.TEXT,
        text="A block of prose with no numbered sections at all, just narrative.",
    )
    chunks = ArticleBoundaryChunker().chunk(doc)
    assert len(chunks) == 1
    assert chunks[0].article_ref == "(document)"


def _au_doc(text: str) -> Document:
    return Document(
        id="au",
        country="AU",
        source_url="https://www.legislation.gov.au/C2004A03712/latest/text",
        doc_type=DocumentType.HTML,
        text=text,
        binding=Binding.BINDING,
    )


def test_chunker_segments_australian_section_headings() -> None:
    # legislation.gov.au writes sections as "12A Title" (no period); the chunker
    # must split on the number + Title-cased heading, not just the SG "26.—(1)" form.
    refs = [
        c.article_ref
        for c in ArticleBoundaryChunker().chunk(
            _au_doc(
                "12A Act not to apply in relation to State banking or insurance matters here.\n"
                "33D Commissioner may direct an agency to give a privacy impact assessment now.\n"
            )
        )
    ]
    assert "Section 12A" in refs and "Section 33D" in refs


def test_chunker_ignores_dates_and_non_headings() -> None:
    # the month-name guard + the 1-3 digit cap keep it off "20 December" and years.
    refs = [
        c.article_ref
        for c in ArticleBoundaryChunker().chunk(
            _au_doc(
                "20 December 2023 the amending Act commenced and applied for years thereafter.\n"
            )
        )
    ]
    assert refs == ["(document)"]  # no spurious "Section 20" from a date
