"""Multilingual (final-round) mining path: a foreign-language statute must reach
the mapper instead of being filtered out by the English-only heuristics.

These pin the deterministic enabling changes (script detection, foreign section
chunking, relevance defer, all-candidate admission). The actual mapping of the
foreign text is done by the live Gemini mapper (the offline stub is English-only),
verified separately in the live sweep.
"""

from __future__ import annotations

import pytest

from ardea.adapters.extract.chunker import ArticleBoundaryChunker
from ardea.domain.language import is_foreign_script, non_latin_ratio
from ardea.domain.models import Binding, Document, DocumentType


def _doc(text: str) -> Document:
    return Document(
        id="d",
        country="XX",
        source_url="x",
        doc_type=DocumentType.HTML,
        title="t",
        text=text,
        binding=Binding.BINDING,
    )


@pytest.mark.parametrize(
    ("text", "foreign"),
    [
        ("An organisation shall not transfer personal data.", False),
        ("มาตรา ๒๘ การส่งข้อมูลส่วนบุคคลไปยังต่างประเทศ", True),  # Thai
        ("第三十八条 个人信息处理者向境外提供个人信息", True),  # Chinese
        ("Статья 12 трансграничная передача персональных данных", True),  # Russian (mostly)
        ("", False),
    ],
)
def test_is_foreign_script(text: str, foreign: bool) -> None:
    assert is_foreign_script(text) is foreign


def test_non_latin_ratio_bounds() -> None:
    assert non_latin_ratio("abc") == 0.0
    assert non_latin_ratio("มาตรา") == 1.0


def test_chunker_segments_thai_section_headers() -> None:
    text = (
        "มาตรา ๑๙ ผู้ควบคุมข้อมูลส่วนบุคคลต้องได้รับความยินยอม\n\n"
        "มาตรา ๒๘ การส่งหรือโอนข้อมูลส่วนบุคคลไปยังต่างประเทศต้องมีมาตรฐานที่เพียงพอ"
    )
    chunks = ArticleBoundaryChunker().chunk(_doc(text))
    refs = [c.article_ref for c in chunks]
    assert refs == ["มาตรา ๑๙", "มาตรา ๒๘"]  # the Thai marker IS the locator
    # every chunk body is a real substring of the source (citation resolves)
    for c in chunks:
        assert c.text in text or text[c.char_start : c.char_end].strip() == c.text


def test_chunker_segments_chinese_and_russian_headers() -> None:
    zh = ArticleBoundaryChunker().chunk(
        _doc(
            "第三十八条 个人信息处理者向境外提供个人信息的应当具备下列条件之一。\n\n"
            "第四十条 关键信息基础设施运营者收集的个人信息应当在境内存储。"
        )
    )
    assert [c.article_ref for c in zh] == ["第三十八条", "第四十条"]
    ru = ArticleBoundaryChunker().chunk(
        _doc(
            "Статья 12 трансграничная передача персональных данных в иностранное государство.\n\n"
            "Статья 18 оператор обеспечивает локализацию персональных данных граждан."
        )
    )
    assert [c.article_ref for c in ru] == ["Статья 12", "Статья 18"]


def test_foreign_doc_without_headers_falls_back_to_paragraphs() -> None:
    # No section markers, but foreign script -> paragraph chunks (mappable), not a
    # single "(document)" blob (which would be dropped as non-legal).
    text = "ข้อมูลส่วนบุคคลต้องได้รับความคุ้มครอง\n\nการโอนข้อมูลไปต่างประเทศต้องมีมาตรฐานเพียงพอ"
    chunks = ArticleBoundaryChunker().chunk(_doc(text))
    assert len(chunks) == 2
    assert all(c.article_ref.startswith("¶") for c in chunks)
    assert all(c.article_ref != "(document)" for c in chunks)


def test_english_doc_without_headers_stays_single_blob() -> None:
    # Unchanged English behaviour: no headers -> one (document) chunk.
    chunks = ArticleBoundaryChunker().chunk(_doc("An Act with no numbered sections at all."))
    assert len(chunks) == 1 and chunks[0].article_ref == "(document)"


def test_relevance_defers_for_foreign_text() -> None:
    from ardea.pipeline.discovery import DiscoveryAgent

    kws = {"cross-border", "personal data"}
    # English text is judged by keywords...
    assert DiscoveryAgent._is_relevant("a law about widgets", kws) is False
    assert DiscoveryAgent._is_relevant("a personal data law", kws) is True
    # ...but a Thai statute can't be, so it is deferred to the mapper (True).
    assert DiscoveryAgent._is_relevant("มาตรา ๒๘ ข้อมูลส่วนบุคคล", kws) is True


def test_rank_candidates_admits_all_for_foreign_chunk() -> None:
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import Chunk, Pillar
    from ardea.pipeline.nodes import _rank_candidates

    c = build_container(get_settings())
    specs = c.registry.regulatory_for_pillar(Pillar.CROSS_BORDER)
    vecs = c.embedder.embed([f"{s.name}. {s.definition}" for s in specs])
    thai = Chunk(
        id="c",
        document_id="d",
        article_ref="มาตรา ๒๘",
        text="มาตรา ๒๘ การส่งหรือโอนข้อมูลส่วนบุคคลไปยังต่างประเทศ",
        char_start=0,
        char_end=40,
    )
    ranked = _rank_candidates(c, thai, specs, vecs)
    # Every indicator is admitted so the multilingual mapper can judge relevance.
    assert {rc.spec.code for rc in ranked} == {s.code for s in specs}
