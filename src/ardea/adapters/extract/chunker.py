"""Article/section-boundary chunker.

Splits a document's normalised text into provision-sized chunks anchored on
legal section headers (e.g. ``26.—(1)`` in Singapore drafting, ``Section 13``,
``Art. 4``). Each chunk records its real character offsets into the document
text so that downstream citations resolve to exact source spans. Pure / no I/O.
"""

from __future__ import annotations

import re

from ardea.domain.language import is_foreign_script
from ardea.domain.models import Chunk, Document

# Section starts: an optional "Section "/"Art."/"Regulation " label, then a number
# (optionally a trailing letter, e.g. 26A), then EITHER a dot + sub-paragraph
# marker ("26.—(1)", SG/MY/SSO drafting) OR whitespace + a Title-cased heading
# word ("12A Act not to apply", "33D Commissioner may direct" — Australian
# legislation.gov.au drafting). The month-name guard keeps it off dates like
# "20 December"; the 1-3 digit cap keeps it off years. Anchored at line start.
_SECTION_RE = re.compile(
    r"(?m)^[ \t]*(?:Section|Sec\.?|Article|Art\.?|Regulation|Reg\.?|Clause)?\s*"
    r"(\d{1,3}[A-Z]?)"
    r"(?:\.(?=\s|—|\(|—)"
    r"|\s+(?=[A-Z][a-z])(?!(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)))"
)

# Foreign-language section headers (final round): Thai มาตรา, Chinese 第…条/條,
# Russian Статья, Indonesian Pasal — each followed by a native or Arabic number.
# The whole matched header is the locator (e.g. "มาตรา ๒๘"), so a citation still
# points at the real provision even when the LLM maps the original-language text.
_FOREIGN_SECTION_RE = re.compile(
    r"(?m)^[ \t]*("
    r"มาตรา\s*[๐-๙\d]+"
    r"|第\s*[〇零一二三四五六七八九十百千0-9]+\s*[条條]"
    r"|Статья\s*\d+"
    r"|Pasal\s*\d+"
    r")"
)


def _label(num: str) -> str:
    return f"Section {num}"


class ArticleBoundaryChunker:
    """Splits documents at section boundaries; falls back to a single chunk."""

    def __init__(self, min_chunk_chars: int = 30):
        self.min_chunk_chars = min_chunk_chars

    def chunk(self, document: Document) -> list[Chunk]:
        text = document.text
        # Page provenance: a single-page document (typical of a scanned subsidiary
        # instrument or a one-page native PDF) has every provision on page 1. We
        # only claim a page when it is unambiguous; multi-page char->page mapping
        # is tracked separately. HTML carries no page_count, so this stays None.
        page = 1 if document.page_count == 1 else None

        # Latin drafting first (the common case, "Section 26"); then foreign-language
        # headers (มาตรา / 第…条 / Статья / Pasal) so a non-English statute is still
        # segmented into provisions and reaches the (multilingual) mapper.
        anchors = [(m.start(), _label(m.group(1))) for m in _SECTION_RE.finditer(text)]
        if not anchors:
            anchors = [(m.start(), m.group(1).strip()) for m in _FOREIGN_SECTION_RE.finditer(text)]
        if not anchors:
            # No recognised section header. A foreign-language statute would other-
            # wise collapse to one un-mappable (document) blob, so fall back to
            # paragraph-sized chunks; English text keeps the single-blob behaviour.
            if is_foreign_script(text):
                return self._paragraphs(document, page) or [self._whole(document, page)]
            return [self._whole(document, page)]

        chunks: list[Chunk] = []
        for i, (start, ref) in enumerate(anchors):
            end = anchors[i + 1][0] if i + 1 < len(anchors) else len(text)
            body = text[start:end].strip()
            if len(body) < self.min_chunk_chars:
                continue
            chunks.append(
                Chunk(
                    id=f"{document.id}::{ref.replace(' ', '_')}@{start}",
                    document_id=document.id,
                    article_ref=ref,
                    hierarchy=ref,
                    text=body,
                    char_start=start,
                    char_end=end,
                    page=page,
                )
            )
        return chunks or [self._whole(document, page)]

    def _paragraphs(self, document: Document, page: int | None) -> list[Chunk]:
        """Paragraph-sized chunks for a statute with no recognised section header
        (foreign-language fallback). Splits on blank lines, keeping real char
        offsets so citations still resolve to exact source spans."""
        text = document.text
        chunks: list[Chunk] = []
        pos = 0
        for i, para in enumerate(re.split(r"\n[ \t]*\n", text), start=1):
            start = text.find(para, pos)
            if start < 0:
                start = pos
            pos = start + len(para)
            body = para.strip()
            if len(body) < self.min_chunk_chars:
                continue
            ref = f"¶{i}"
            chunks.append(
                Chunk(
                    id=f"{document.id}::{ref}@{start}",
                    document_id=document.id,
                    article_ref=ref,
                    hierarchy=ref,
                    text=body,
                    char_start=start,
                    char_end=start + len(para),
                    page=page,
                )
            )
        return chunks

    def _whole(self, document: Document, page: int | None = None) -> Chunk:
        return Chunk(
            id=f"{document.id}::whole",
            document_id=document.id,
            article_ref="(document)",
            text=document.text,
            char_start=0,
            char_end=len(document.text),
            page=page,
        )
