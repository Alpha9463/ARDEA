"""Extraction (L2): route raw content by type, normalise to a Document, chunk it.

* HTML  -> Trafilatura (boilerplate removal), BeautifulSoup fallback.
* native PDF -> PyMuPDF (preserves hierarchy + page numbers).
* scanned PDF -> OcrPort (CER gate).
* DOCX -> python-docx.
* text/markdown -> passthrough (used by fixtures + already-decoded fetchers).

Heavy parsers are imported lazily so the offline text path needs no extras.
"""

from __future__ import annotations

import re
import uuid

from ardea.adapters.extract.chunker import ArticleBoundaryChunker
from ardea.adapters.ocr import compute_cer, ocr_reference
from ardea.domain.models import Binding, Chunk, Document, DocumentType
from ardea.ports import OcrPort, RawContent

# OCR is flagged for review above this character-error-rate (RDTII brief: 5%).
OCR_CER_GATE = 0.05

# Section-number -> anchor id, parsed from the RAW html (trafilatura strips ids,
# so the deep-link map must be read from the source markup). Match any element
# carrying an id whose visible text opens with a section marker, and key on the
# number in the TEXT — so the map is agnostic to each portal's id scheme
# (sso `pr26`, frl `sec16C`, lom `seksyen-129`). The leading whitespace before
# `id=` keeps it from matching `data-id`/`aria-*` style attributes.
_ID_ELEMENT_RE = re.compile(r"""(?is)<(\w+)\b[^>]*?\sid=["']([^"']+)["'][^>]*>(.*?)</\1>""")
_SECTION_LEAD_RE = re.compile(r"^\s*(?:Section\s+|Regulation\s+|Reg\.?\s+)?(\d{1,3}[A-Z]?)\b")


def _normalise_whitespace(text: str) -> str:
    # De-hyphenate words broken across line ends, then collapse runs of blank lines.
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _doc_type(raw: RawContent) -> DocumentType:
    ctype = raw.content_type.lower()
    url = raw.url.lower()
    if (
        "html" in ctype
        or url.endswith((".html", ".htm"))
        or (raw.text is not None and "<html" in (raw.text[:200].lower()))
    ):
        return DocumentType.HTML
    if "pdf" in ctype or url.endswith(".pdf"):
        return DocumentType.PDF_NATIVE
    if "word" in ctype or url.endswith((".docx", ".doc")):
        return DocumentType.DOCX
    return DocumentType.TEXT


class RoutingExtractor:
    """ExtractorPort: picks an engine per content type and chunks the result."""

    def __init__(self, ocr: OcrPort | None = None):
        self._ocr = ocr
        self._chunker = ArticleBoundaryChunker()

    def extract(self, raw: RawContent, country: str) -> Document:
        doc_type = _doc_type(raw)
        text, page_count, ocr_cer, resolved_type, page_offsets = self._to_text(raw, doc_type)
        # The native-PDF path normalises per page so page_offsets stay aligned with
        # the final text; every other path normalises the whole blob here.
        if page_offsets is None:
            text = _normalise_whitespace(text)
        anchors: dict[str, str] = {}
        if resolved_type is DocumentType.HTML:
            html = (
                raw.text if raw.text is not None else (raw.data or b"").decode("utf-8", "replace")
            )
            anchors = self._html_anchors(html)
        return Document(
            id=uuid.uuid5(uuid.NAMESPACE_URL, raw.url).hex,
            country=country,
            source_url=raw.url,
            doc_type=resolved_type,
            title=self._title(raw, resolved_type, text),
            # Sourced from the document's own cover statement; None when it makes
            # none. The runner still prefers the Round-1 inventory when present.
            last_amended=self._cover_last_amended(text),
            text=text,
            page_count=page_count,
            ocr_cer=ocr_cer,
            source_path=raw.source_path,
            binding=Binding.UNKNOWN,
            anchors=anchors,
            page_offsets=page_offsets,
        )

    def chunk(self, document: Document) -> list[Chunk]:
        return self._chunker.chunk(document)

    # -- engine routing ------------------------------------------------------
    # Returns (text, page_count, ocr_cer, resolved_type, page_offsets). page_offsets
    # is the per-page char-start map for native multi-page PDFs (pinpoint locators);
    # None for every single-blob source (HTML / text / DOCX / scanned OCR).
    def _to_text(
        self, raw: RawContent, doc_type: DocumentType
    ) -> tuple[str, int | None, float | None, DocumentType, list[int] | None]:
        if raw.text is not None and doc_type in (DocumentType.TEXT, DocumentType.HTML):
            if doc_type is DocumentType.HTML:
                return self._html_to_text(raw.text), None, None, DocumentType.HTML, None
            return raw.text, None, None, DocumentType.TEXT, None
        if doc_type is DocumentType.HTML:
            html = raw.text if raw.text is not None else raw.data.decode("utf-8", "replace")
            return self._html_to_text(html), None, None, DocumentType.HTML, None
        if doc_type is DocumentType.PDF_NATIVE:
            return self._pdf_to_text(raw)
        if doc_type is DocumentType.DOCX:
            return self._docx_to_text(raw.data), None, None, DocumentType.DOCX, None
        decoded = raw.text if raw.text is not None else raw.data.decode("utf-8", "replace")
        return decoded, None, None, DocumentType.TEXT, None

    def _html_to_text(self, html: str) -> str:
        try:
            import trafilatura  # lazy (extra: extract)

            extracted = trafilatura.extract(html, include_comments=False, include_tables=True)
            if extracted:
                return str(extracted)
        except ImportError:
            pass
        # Fallback: strip tags but turn block-level boundaries into newlines so
        # the section chunker still sees one provision per line.
        text = re.sub(r"(?is)<head.*?</head>", " ", html)
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>|<br\s*/?>", "\n", text)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = re.sub(r"[ \t]+", " ", text)
        return text

    def _pdf_to_text(
        self, raw: RawContent
    ) -> tuple[str, int | None, float | None, DocumentType, list[int] | None]:
        import fitz  # lazy (extra: extract) — PyMuPDF

        data = raw.data
        doc = fitz.open(stream=data, filetype="pdf")
        pages = [page.get_text("text") for page in doc]
        page_count = doc.page_count
        doc.close()
        raw_text = "\n".join(pages)
        # Heuristic: an (almost) empty text layer means a scanned/image PDF -> OCR.
        # OCR yields one normalised blob (page boundaries are lost), so no offsets.
        if len(raw_text.strip()) < 40 * max(page_count, 1) and self._ocr is not None:
            ocr_text, cer = self._ocr.ocr(data)
            # Promote the proxy CER to a TRUE character-error-rate (edit distance vs a
            # known transcript) when ground truth is registered for this scan; the
            # proxy stands in for live scans that have no transcript.
            reference = ocr_reference(raw.source_path or raw.url)
            if reference is not None:
                cer = compute_cer(ocr_text, reference)
            return ocr_text, page_count, cer, DocumentType.PDF_SCANNED, None
        # Native PDF: normalise each page, then join — recording where each page
        # starts in the joined text, so a citation's char offset maps to its true
        # page (pinpoint "page N" locators on multi-page sources). Each page is
        # already stripped+collapsed, so the joined text is a fixed point of
        # _normalise_whitespace and the offsets stay exact.
        norm_pages = [_normalise_whitespace(p) for p in pages]
        separator = "\n\n"
        offsets: list[int] = []
        pos = 0
        for page_text in norm_pages:
            offsets.append(pos)
            pos += len(page_text) + len(separator)
        return separator.join(norm_pages), page_count, None, DocumentType.PDF_NATIVE, offsets

    def _docx_to_text(self, data: bytes) -> str:
        import io

        import docx  # lazy (extra: extract)

        document = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in document.paragraphs)

    # A statute's short title lives in its <h1> (clean) or <title> (often suffixed
    # with the portal name). Prefer those: boilerplate removal can otherwise leave
    # the first body line as the act's long preamble ("An Act to govern…"), which
    # is both a poor Law Name and unstable across extraction engines.
    _PORTAL_SUFFIX = re.compile(r"\s+[—–|]\s+.{0,40}$|\s+-\s+.{0,40}$")

    # A statute PDF opens with PUBLISHER boilerplate, not its own name, and the act
    # title is frequently WRAPPED across lines:
    #     THE STATUTES OF THE REPUBLIC OF SINGAPORE   <- banner
    #     PERSONAL DATA PROTECTION                    <- title, line 1
    #     ACT 2012                                    <- title, line 2
    # Taking "the first long line" therefore yields the banner. That is not merely
    # an ugly Law Name: NEW/KNOWN matching is keyed on the law name, so a banner
    # title makes every rediscovered provision miss the registry and tag NEW —
    # silently OVER-CLAIMING the 20-point NEW-evidence differentiator.
    _TITLE_SKIP = re.compile(
        r"(?i)^(the statutes of|statutes of|the law revision commission"
        r"|under the authority of|the revised edition of the laws act|prepared and published"
        r"|republic of|commonwealth of|laws of malaysia|federal government gazette"
        r"|government of|attorney-general|first published|reprinted)\b"
    )
    # Where the cover matter ends — past here we are into the body, not the title.
    _TITLE_STOP = re.compile(
        r"(?i)^(\d{4} revised edition|revised edition|this revised edition|informal consolidation"
        r"|arrangement of sections|table of (contents|provisions)|part [0-9ivx]|an act to"
        r"|be it enacted|short title|preliminary|section)\b"
    )
    _TITLE_TYPE = re.compile(
        r"(?i)\b(act|regulations?|order|rules|code|ordinance|decree|enactment)\b"
    )

    # Statute cover pages state their own amendment currency, e.g. SSO's "This
    # revised edition incorporates all amendments up to and including 1 December
    # 2021", or the Federal Register of Legislation's "Includes amendments up to:
    # Act No. 31, 2024". The template's Last Amended wants the YEAR of the most
    # recent amendment, so ONLY an explicit statement about amendments counts —
    # never a print date, a commencement date, or a bare year on the page.
    _LAST_AMENDED_RE = re.compile(
        r"(?i)(?:amendments?\s+up\s+to\s+and\s+including|includes?\s+amendments?\s+up\s+to"
        r"|incorporat\w*\s+all\s+amendments?\s+up\s+to(?:\s+and\s+including)?"
        r"|last\s+amended(?:\s+in|\s+on)?)"
        r"[^\n]{0,60}?(\d{4})\b"
    )

    def _cover_last_amended(self, text: str) -> str | None:
        """Year of the most recent amendment, per the document's OWN statement.

        Returns None rather than guessing: a blank Last Amended is neutral, a wrong
        one misleads. Only the cover matter is searched, so a year in the body (a
        cross-referenced Act, a defined term) can never be mistaken for it.
        """
        head = "\n".join(text.splitlines()[:40])
        match = self._LAST_AMENDED_RE.search(head)
        return match.group(1) if match else None

    @staticmethod
    def _smart_case(title: str) -> str:
        """Title-case a SHOUTED cover title; leave already-cased text alone."""
        letters = [c for c in title if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
            return title.title()
        return title

    def _cover_title(self, text: str) -> str | None:
        """The act's short title from a PDF cover page, joining wrapped lines.

        Returns None rather than a guess: the caller keeps its existing fallback.
        """
        buf: list[str] = []
        for line in text.splitlines()[:40]:
            t = " ".join(line.split())
            if not t:
                continue
            if self._TITLE_STOP.match(t):
                break
            if self._TITLE_SKIP.match(t):
                buf.clear()  # boilerplate: the real title follows the banner
                continue
            buf.append(t)
            cand = " ".join(buf)
            # Only accept once a legal instrument type word appears, so a wrapped
            # title ("PERSONAL DATA PROTECTION" + "ACT 2012") is joined, not cut.
            if len(cand) >= 8 and self._TITLE_TYPE.search(cand):
                return self._smart_case(cand)[:160]
        return None

    def _title(self, raw: RawContent, doc_type: DocumentType, text: str) -> str:
        if doc_type is DocumentType.HTML:
            html = raw.text if raw.text is not None else raw.data.decode("utf-8", "replace")
            heading = self._html_heading(html)
            if heading:
                return heading
        else:
            cover = self._cover_title(text)
            if cover:
                return cover
        for line in text.splitlines():
            line = line.strip()
            if len(line) > 8:
                return line[:160]
        return raw.url

    def _html_anchors(self, html: str) -> dict[str, str]:
        """Map a section number to the id of the element that introduces it, so an
        HTML citation can deep-link to the exact clause. First id per number wins."""
        anchors: dict[str, str] = {}
        for _tag, el_id, inner in _ID_ELEMENT_RE.findall(html):
            text = re.sub(r"(?s)<[^>]+>", " ", inner)
            text = re.sub(r"\s+", " ", text).strip()
            match = _SECTION_LEAD_RE.match(text)
            if match:
                anchors.setdefault(match.group(1), el_id)
        return anchors

    def _html_heading(self, html: str) -> str | None:
        for tag in ("h1", "title"):
            match = re.search(rf"(?is)<{tag}[^>]*>(.*?)</{tag}>", html)
            if not match:
                continue
            title = re.sub(r"(?s)<[^>]+>", " ", match.group(1))
            title = re.sub(r"\s+", " ", title).strip()
            if tag == "title":  # drop a " — Site Name" portal suffix; <h1> rarely has one
                title = self._PORTAL_SUFFIX.sub("", title).strip()
            if title:
                return title[:160]
        return None
