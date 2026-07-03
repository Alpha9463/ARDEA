"""Generate image-only ("scanned") PDF fixtures for the OCR demo.

The real government portals serve clean, text-layered HTML/PDF, so a live crawl
never exercises the OCR path. To demonstrate ARDEA's scanned-document capability
for every supported economy, we bundle a curated *image-only* PDF per country:
the economy's real cross-border-transfer provision, rendered as a picture with
**no text layer**. The extractor therefore routes it to OCR exactly as it would a
genuine downloadable print copy, and the verbatim verifier still passes because
the OCR'd text matches the cited snippet.

Run: ``python scripts/make_scanned_fixtures.py`` (writes into data/fixtures/).
Idempotent — safe to re-run. This generates the AU and MY twins; SG ships a
hand-made scan that this script does not regenerate.
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import fitz  # PyMuPDF (extra: extract)
from PIL import Image, ImageDraw, ImageFont

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"

# Candidate serif faces (a printed statute look); first that exists wins.
_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/Library/Fonts/Times New Roman.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


# Each entry: real statute text (faithful to the bundled HTML twin), with each
# provision on its own line so the section chunker segments it post-OCR.
#
# These strings are ALSO the ground-truth transcript for the true OCR CER metric:
# data/fixtures/ocr_ground_truth.json must stay in sync (title + subtitle + body),
# enforced by tests/unit/test_ocr.py::test_ground_truth_matches_fixture_generator.
# If you edit a DOCS entry, regenerate the scan AND update that JSON.
DOCS: dict[str, dict[str, object]] = {
    "au_my_health_records_scanned.pdf": {
        "title": "MY HEALTH RECORDS ACT 2012",
        "subtitle": "Section 77 — Records must not be held or processed outside Australia",
        "body": (
            "77.—(1) A registered repository operator, registered portal operator or "
            "registered contracted service provider must not hold, take, process or "
            "handle records that contain personal information, or cause such records "
            "to be held, taken, processed or handled, at a place outside Australia, "
            "and such personal information must be processed in Australia.\n\n"
            "77.—(2) Subsection (1) does not apply to the extent that the record does "
            "not include personal information or identifying information about a "
            "consumer, or to information that relates solely to the operation of a "
            "computer program outside Australia."
        ),
    },
    # Two-page scan: exercises multi-page OCR — per-page char offsets give the
    # cited subsections REAL "page N" locators and make the OCR drawer's page
    # navigation demoable. The joined text (pages joined with "\n\n", exactly how
    # the extractor joins OCR pages) is byte-identical to the previous single-page
    # body, so the CER ground truth and every existing pin stay valid.
    "my_pdpa_transfer_scanned.pdf": {
        "title": "PERSONAL DATA PROTECTION ACT 2010",
        "subtitle": "Part III — Transfer of personal data outside Malaysia",
        "pages": [
            (
                "129.—(1) A data user shall not transfer any personal data of a data "
                "subject to a place outside Malaysia unless to such place as specified by "
                "the Minister, by notification published in the Gazette."
            ),
            (
                "129.—(3) Subsection (1) shall not apply where the data subject has given "
                "his consent to the transfer of his personal data to a place outside "
                "Malaysia.\n\n"
                "129.—(4) Notwithstanding subsection (1), a data user may transfer any "
                "personal data to a place outside Malaysia if the data user has taken all "
                "reasonable precautions and exercised all due diligence to ensure that the "
                "personal data will be afforded a comparable standard of protection."
            ),
        ],
    },
}


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    raise SystemExit("No TrueType serif font found; install one or edit _FONT_CANDIDATES.")


def _wrap(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int
) -> list[str]:
    """Greedy word-wrap; preserves blank lines (paragraph breaks)."""
    lines: list[str] = []
    for para in text.split("\n"):
        if not para.strip():
            lines.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if draw.textlength(trial, font=font) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def doc_pages(spec: dict[str, object]) -> list[str]:
    """The per-page body texts: a multi-page spec lists them under ``pages``;
    a single-page spec carries one ``body``."""
    if "pages" in spec:
        return list(spec["pages"])  # type: ignore[arg-type]
    return [str(spec["body"])]


def full_text(spec: dict[str, object]) -> str:
    """The ground-truth transcript: title/subtitle heading + the page bodies joined
    with the SAME separator the extractor uses when joining OCR'd pages."""
    return f"{spec['title']}\n{spec['subtitle']}\n\n" + "\n\n".join(doc_pages(spec))


def _render_page(title: str | None, subtitle: str | None, body: str) -> bytes:
    """One image-only page as a grayscale JPEG (no text layer)."""
    width, height = 1240, 1754
    margin = 110
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)

    title_font = _load_font(40)
    sub_font = _load_font(28)
    body_font = _load_font(30)

    y = margin
    if title:
        draw.text((margin, y), title, fill="black", font=title_font)
        y += 70
    if subtitle:
        for line in _wrap(draw, subtitle, sub_font, width - 2 * margin):
            draw.text((margin, y), line, fill="black", font=sub_font)
            y += 40
        y += 30
    for line in _wrap(draw, body, body_font, width - 2 * margin):
        if line == "":
            y += 22
            continue
        draw.text((margin, y), line, fill="black", font=body_font)
        y += 46

    # Grayscale JPEG keeps the fixture small (a mostly-white page compresses
    # hard) while staying crisp enough for near-zero-CER OCR — a realistic scan.
    buf = io.BytesIO()
    img.convert("L").save(buf, format="JPEG", quality=70, optimize=True)
    return buf.getvalue()


def render(spec: dict[str, object]) -> bytes:
    """Render the provision as an image-only (no text layer) PDF — one PDF page per
    entry in ``pages`` (heading only on the first page, like a real print copy)."""
    width, height = 1240, 1754
    doc = fitz.open()
    for i, body in enumerate(doc_pages(spec)):
        jpeg = _render_page(
            str(spec["title"]) if i == 0 else None,
            str(spec["subtitle"]) if i == 0 else None,
            body,
        )
        page = doc.new_page(width=width * 72 / 150, height=height * 72 / 150)
        page.insert_image(page.rect, stream=jpeg)
    out = doc.tobytes(deflate=True, garbage=4)
    doc.close()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="(reserved) regenerate every scan")
    ap.parse_args()
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, spec in DOCS.items():
        path = FIXTURES / name
        path.write_bytes(render(spec))
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
