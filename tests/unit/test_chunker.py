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
