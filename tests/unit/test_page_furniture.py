"""Repeated page furniture must never reach a chunk — and must never take law with it.

A statute PDF prints a running header/footer on every page. It survives PyMuPDF
extraction, the chunker splits around it, and the LLM then quotes it as a
`verbatim_excerpt` — page furniture exported to a UN judge as legal evidence. It
PASSES the verbatim gate (the text really is in the document), so only removing it
before chunking can fix it.

The counterweight, and the reason this module is deliberately dumb: a false positive
DELETES REAL LAW, which is strictly worse than leaving furniture in. The bulk of the
tests below are the counterweight — they pin law that MUST survive, each one a live
failure of an earlier, cleverer design.
"""

from __future__ import annotations

import pytest

from ardea.adapters.extract import (
    _FURNITURE_MAX_CHARS,
    _FURNITURE_MIN_DOC_PAGES,
    _FURNITURE_MIN_RATIO,
    _furniture_key,
    _furniture_ratios,
    _is_eligible,
    _join_pages,
    _normalise_whitespace,
    _strip_page_furniture,
)
from ardea.domain.models import Document, DocumentType

# One page of the cached SSO PDPA text layer, verbatim from PyMuPDF: a five-line
# block at the foot of the page with the page NUMBER buried inside it, and a trailing
# blank line. The folio is ENCLOSED by furniture on both sides ("2020 Ed." above,
# "Informal Consolidation" below) — the only shape the folio bridge can cross.
_SSO_FOOTER = [
    "Personal Data Protection",
    "Act 2012",
    "2020 Ed.",
    "{page}",
    "Informal Consolidation - version in force from 5/12/2025",
    "",
]

# The footer as it prints on a page that has NO running head and NO folio — the shape
# of the cached CA2018 comparative table (p119). Nothing spends the walk's budget
# before it reaches the body, which is exactly why that page is the dangerous one.
_FOOTER_ONLY = ["Informal Consolidation - version in force from 5/12/2025", ""]


def _sso_page(page_no: int, *body: str) -> str:
    return "\n".join([*body, *(ln.format(page=page_no) for ln in _SSO_FOOTER)])


# Real provisions differ in WORDS, not just in a number. Pages that vary only by digit
# would be an artefact of the fixture, not of the document; these give each page
# genuinely distinct wording.
_SUBJECTS = [
    "consent",
    "notification",
    "access",
    "correction",
    "accuracy",
    "protection",
    "retention",
    "transfer",
    "accountability",
    "portability",
    "disclosure",
    "collection",
]


def _provision(page_no: int) -> str:
    subject = _SUBJECTS[(page_no - 1) % len(_SUBJECTS)]
    return f"{page_no}.—(1) An organisation must comply with the {subject} obligation."


def _pages_doc(pages: list[str]) -> Document:
    text, offsets = _join_pages([_normalise_whitespace(p) for p in _strip_page_furniture(pages)])
    return Document(
        id="d",
        country="SG",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012?ViewType=Pdf",
        doc_type=DocumentType.PDF_NATIVE,
        text=text,
        page_count=len(pages),
        page_offsets=offsets,
    )


# -- the defect ----------------------------------------------------------------


def test_running_header_and_footer_are_stripped_from_every_page() -> None:
    """The exact rows that shipped to CSV: "Personal Data Protection Act 2012" cited
    as Section 10, and the "Informal Consolidation" footer cited as Section 16."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 13)]
    joined = "\n".join(_strip_page_furniture(pages))

    assert "Informal Consolidation" not in joined
    assert "2020 Ed." not in joined
    assert "Personal Data Protection" not in joined
    assert "Act 2012" not in joined
    for i in range(1, 13):
        assert _provision(i) in joined  # ...while every provision survived intact


def test_furniture_is_stripped_from_the_top_edge_too() -> None:
    """Some portals print the running head at the TOP. A bottom-only stripper would
    leave half the corpus's furniture citable."""
    pages = [
        "\n".join(["Personal Data Protection", "Act 2012", _provision(i)]) for i in range(1, 13)
    ]
    joined = "\n".join(_strip_page_furniture(pages))
    assert "Personal Data Protection" not in joined
    for i in range(1, 13):
        assert _provision(i) in joined


def test_blank_last_line_does_not_hide_the_footer() -> None:
    """The SSO text layer ends each page with a blank line. If the inward walk treated
    it as a real line it would stop dead and strip nothing."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 13)]
    assert all(p.endswith("\n") for p in pages)  # the trap is real
    assert "Informal Consolidation" not in "\n".join(_strip_page_furniture(pages))


def test_page_number_buried_inside_the_footer_does_not_block_the_walk() -> None:
    """Why the folio bridge exists at all. The page number sits BETWEEN "Act 2012" and
    the "Informal Consolidation" line, and its slot swaps between recto and verso.
    Without a way to pass through it the walk stops on the number and the running
    header above survives on every page. The bridge crosses it on POSITION — furniture
    proven by recurrence on both sides — never on the line looking numeric."""
    pages = []
    for i in range(1, 13):
        block = ["Personal Data Protection", "Act 2012"]
        # the number's slot alternates, exactly as the real PDF prints it
        block += [str(i), "2020 Ed."] if i % 2 else ["2020 Ed.", str(i)]
        block += ["Informal Consolidation - version in force from 5/12/2025", ""]
        pages.append("\n".join([_provision(i), *block]))

    joined = "\n".join(_strip_page_furniture(pages))
    assert "Personal Data Protection" not in joined
    assert "Act 2012" not in joined
    for i in range(1, 13):
        assert _provision(i) in joined


# -- the counterweight: never delete real law ----------------------------------


def test_penalty_lines_differing_only_in_amount_are_not_merged() -> None:
    """BLOCKER 1. The previous key collapsed every digit run to '#', so
        'Penalty: 60 penalty units.'  ->  'penalty: # penalty units.'
        'Penalty: 500 penalty units.' ->  'penalty: # penalty units.'
    were ONE key — the standard Commonwealth offence form, real law in an in-scope
    economy, deleted as a single piece of furniture. The key is EXACT now: there is no
    collapse of any kind, so these keep their full, distinct text and can never pool
    their counts."""
    a, b = "Penalty: 60 penalty units.", "Penalty: 500 penalty units."
    assert _furniture_key(a) != _furniture_key(b)

    # ...and end to end, at the page edge, on a document long enough to strip.
    pages = [_sso_page(i, _provision(i), a if i % 2 else b) for i in range(1, 13)]
    stripped = _strip_page_furniture(pages)
    joined = "\n".join(stripped)

    assert "Informal Consolidation" not in joined  # furniture still goes
    assert sum(a in p for p in stripped) == 6
    assert sum(b in p for p in stripped) == 6


def test_a_rates_schedule_of_distinct_numeric_rows_survives_whole() -> None:
    """BLOCKER 1, the damaging form. Under digit-collapse every row of a rates
    schedule collapsed to ONE key ('item # rate of duty # cents per kilogram'), so the
    rows were unanimous across the document and the walk ate every row it could reach:
    on the rejected tree this fixture loses 140 of 200 rows of real law. Distinct rows
    now keep distinct keys, so each scores 1/20 = 5% and none is ever eligible."""
    rows = {
        p: [
            f"Item {p * 10 + r}    Rate of duty    {r * 37 + p} cents per kilogram"
            for r in range(10)
        ]
        for p in range(1, 21)
    }
    pages = [_sso_page(p, *rows[p]) for p in range(1, 21)]
    stripped = _strip_page_furniture(pages)

    survived = sum(row in stripped[p - 1] for p in range(1, 21) for row in rows[p])
    assert survived == 200
    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes


def test_the_length_cap_is_measured_on_the_raw_line_not_on_its_key() -> None:
    """BLOCKER 1, the mechanism, isolated. A column-padded schedule row is long; its
    whitespace-collapsed key is short. The cap has to be read off the row, not the key.
    """
    row = "Item 10" + " " * 20 + "Rate of duty" + " " * 20 + "37 cents per kilogram"
    assert len(row.strip()) == 80  # the row is far too long to be a running head...
    assert len(_furniture_key(row) or "") == 42  # ...but its key is not
    assert len(_furniture_key(row) or "") <= _FURNITURE_MAX_CHARS  # a key-side cap PASSES it
    assert not _is_eligible(row)  # eligibility is raw-length, so the row is never touched


def test_a_genuine_proviso_on_three_of_twelve_pages_survives() -> None:
    """BLOCKER 2. Parity scoring divided by ceil(N/2), so an advertised 50% bar really
    bound at ~25% document-wide and a proviso on 3 of 12 pages scored 0.5 and was
    deleted. The ratio is now a straight count over ALL pages: 3/12 = 25%, nowhere
    near 0.6. Pages 2/4/6 put all three in ONE parity class — the case that failed."""
    proviso = "Provided that no such order shall be made."
    assert len(proviso) <= _FURNITURE_MAX_CHARS  # short enough to be eligible: only
    # the ratio protects it, which is the point
    pages = [
        _sso_page(i, _provision(i), *([proviso] if i in (2, 4, 6) else [])) for i in range(1, 13)
    ]
    stripped = _strip_page_furniture(pages)

    assert sum(proviso in p for p in stripped) == 3
    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes


def test_amendment_annotations_survive() -> None:
    """ "[40/2020]" is an amendment annotation — real legal content, short enough to
    clear the length cap and sitting right against the footer. Recurrence is all that
    separates it from furniture. It measures 20.2% at a page edge on the cached PDPA,
    and the highest any real-law line reaches anywhere in the corpus is 24.1%
    ('[36/2014]', Companies Act).

    NOTE what actually saves them HERE: the 5-slot budget is fully consumed by the
    SSO block below, plus contiguity — NOT the ratio. Verified by mutation: with the
    bar at 0.0 (annotation classified as furniture) this line still survives. The
    ratio is pinned separately, by test_ratio_bar_sits_between_real_law_and_furniture."""
    annotated = {2, 3, 7, 10}
    pages = [
        _sso_page(i, _provision(i), *(["[40/2020]"] if i in annotated else []))
        for i in range(1, 13)
    ]
    stripped = _strip_page_furniture(pages)
    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes
    assert sum("[40/2020]" in p for p in stripped) == len(annotated)  # 4/12 = 33%


def test_a_long_line_is_never_furniture_however_often_it_recurs() -> None:
    """The length brake. A running head is a label; a provision is a sentence. Even a
    full line of law repeated verbatim at the edge of every single page — which no
    recurrence rule could tell from furniture — is protected by its raw length."""
    law = (
        "13.—(1) An organisation must not, on or after 2 July 2014, collect, use or "
        "disclose personal data about an individual unless the individual gives consent."
    )
    assert len(law) > _FURNITURE_MAX_CHARS  # the brake is what this test is about
    pages = [_sso_page(i, law) for i in range(1, 13)]
    stripped = _strip_page_furniture(pages)

    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes
    assert sum(law in p for p in stripped) == 12  # every copy of the provision survives


def test_a_line_repeated_mid_page_is_never_reachable() -> None:
    """Furniture is only ever stripped contiguously inward from an edge. A line that
    IS furniture text but sits behind real law is unreachable by construction."""
    pages = [
        _sso_page(i, _provision(i), "Personal Data Protection", _provision(i + 12))
        for i in range(1, 13)
    ]
    stripped = _strip_page_furniture(pages)
    assert all("Personal Data Protection" in p for p in stripped)
    assert "Informal Consolidation" not in "\n".join(stripped)  # the true edge still goes


@pytest.mark.parametrize("n_pages", [1, 2, 3, 7])
def test_short_documents_are_returned_unchanged(n_pages: int) -> None:
    """P5. Below _FURNITURE_MIN_DOC_PAGES there is no recurrence evidence worth acting
    on — on 3 pages every line trivially "recurs on 100% of pages". Most subsidiary
    legislation lives in this band, so the rule declines to act rather than guess."""
    assert n_pages < _FURNITURE_MIN_DOC_PAGES
    pages = [_sso_page(i, _provision(i)) for i in range(1, n_pages + 1)]
    assert _strip_page_furniture(pages) == pages


def test_a_page_is_never_stripped_to_empty() -> None:
    """P1, per page. A page whose every line is furniture keeps ALL of it: there is no
    evidence left that says which part of it was not law, and an emptied page hands
    _join_pages an offset describing text that does not exist."""
    ident = "\n".join(["Personal Data Protection", "Act 2012", "Informal Consolidation"])
    pages = [ident] * 8
    assert _strip_page_furniture(pages) == pages


def test_a_document_of_identical_pages_is_not_erased() -> None:
    """BLOCKER 3. The previous design emptied every page, leaving Document.text == ""
    with page_offsets == [0]*8 — offsets confidently describing a document that no
    longer existed, and page_for_offset(0) returning 8."""
    ident = "\n".join(["Personal Data Protection", "Act 2012", "Informal Consolidation"])
    doc = _pages_doc([ident] * 8)

    assert doc.text != ""
    assert doc.page_offsets is not None
    assert len(doc.page_offsets) == 8
    assert doc.page_offsets == sorted(doc.page_offsets)
    assert doc.page_offsets[0] == 0
    assert len(set(doc.page_offsets)) == 8  # every page still holds its own span
    assert doc.page_for_offset(0) == 1
    for i, start in enumerate(doc.page_offsets):
        assert doc.page_for_offset(start) == i + 1
        assert doc.text[start : start + len(ident)] == ident


def test_a_page_of_furniture_plus_one_line_of_law_keeps_the_law() -> None:
    """The guard must not be all-or-nothing: a page that has ANY content still gets
    its furniture stripped."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 12)]
    pages.append(_sso_page(12))  # a page that is furniture and nothing else
    stripped = _strip_page_furniture(pages)

    assert "Informal Consolidation" not in "\n".join(stripped[:11])
    assert stripped[11] == pages[11]  # ...the all-furniture page is left whole
    for i in range(1, 12):
        assert _provision(i) in stripped[i - 1]


# -- the key -------------------------------------------------------------------


def test_furniture_key_is_exact_and_collapses_nothing() -> None:
    """The key merges NO two distinct lines — not even two bare numbers. Whitespace and
    case are the only things normalised. Distinctness matters twice over: a merged key
    can delete the wrong line, and it can also POOL counts and cross the ratio bar on
    evidence that is not its own."""
    assert _furniture_key("") is None  # blank: transparent, never furniture
    assert _furniture_key("   ") is None
    # Bare numbers stay DISTINCT: this is the line the '#' collapse merged, and the
    # reason CA2018's comparative-table cells '49'/'51' were deleted as one key.
    assert _furniture_key("49") == "49"
    assert _furniture_key("49") != _furniture_key("51")
    assert _furniture_key("17") != _furniture_key("103")
    # ...and nothing else merges either.
    assert _furniture_key("Penalty: 60") != _furniture_key("Penalty: 500")
    assert _furniture_key("[40/2020]") != _furniture_key("[22/2016]")
    assert _furniture_key("Act 2012") != _furniture_key("Act 2013")
    assert _furniture_key("section 5") != _furniture_key("section 6")
    # ...whitespace and case are the ONLY things normalised.
    assert _furniture_key("  2020   Ed. ") == _furniture_key("2020 Ed.") == "2020 ed."
    assert _furniture_key("  17  ") == "17"


# -- BLOCKER: bare numerics at a page edge are CONTENT, not folios --------------


def test_comparative_table_row_of_bare_numerics_survives() -> None:
    """THE BLOCKER, in the exact shape of cached CA2018 p119.

    That page is the act's COMPARATIVE TABLE and prints NO page number and NO running
    head — so nothing spends the walk's budget before the body. Its tail is
        ['[Omitted as having had effect]', '(13)', '49', '51', <footer>]
    where '49' (x=79.8) and '51' (x=258.6) are two CELLS OF ONE ROW at y=475 in the
    page body: the mapping of 2020 Ed. s.49 to Act 9 of 2018 s.51, real published
    content of the Revised Edition.

    On the rejected tree both keyed to '#', '#' scored 97.5% at an edge, and the walk
    ate them — the chunk ended at '(13)'. Verified: rejected tree keeps 0 of the 2
    cells; this tree keeps both."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 20)]
    pages.append("\n".join(["[Omitted as having had effect]", "(13)", "49", "51", *_FOOTER_ONLY]))
    stripped = _strip_page_furniture(pages)

    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes
    assert stripped[-1].split("\n")[:4] == ["[Omitted as having had effect]", "(13)", "49", "51"]


def test_bare_numeric_cells_at_a_page_edge_survive_on_every_page() -> None:
    """The blocker GENERALISED, as the reviewer put it: with a 5-line budget, one slot
    spent on a folio leaves 4, so a schedule of bare numeric cells against a page edge
    lost 4 cells on 100% of pages. Measured on the rejected tree with THIS fixture:
    40 of 200 rows survive (160 deleted) — the header "Schedule page {p}." itself
    digit-collapses to "schedule page #", so under the rejected key it was furniture
    too and BOTH edges stripped. Every row survives now — a bare number is only ever
    removed when furniture encloses it on BOTH sides, and here nothing does."""
    cells = {p: [str(p * 100 + r) for r in range(10)] for p in range(1, 21)}
    pages = ["\n".join([f"Schedule page {p}.", *cells[p], *_FOOTER_ONLY]) for p in range(1, 21)]
    stripped = _strip_page_furniture(pages)

    survived = sum(c in stripped[p - 1].split("\n") for p in range(1, 21) for c in cells[p])
    assert survived == 200
    assert "Informal Consolidation" not in "\n".join(stripped)  # furniture still goes


def test_the_folio_bridge_is_refused_when_the_inward_neighbour_is_not_furniture() -> None:
    """The bridge's gate, isolated. '51' sits directly on the footer, so its OUTWARD
    side is proven furniture — but its inward neighbour '49' is not, so the bridge is
    refused and the walk stops. This is precisely what saves the CA2018 table: a cell
    can only be crossed if furniture encloses it on both sides."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 20)]
    pages.append("\n".join(["Body text.", "49", "51", *_FOOTER_ONLY]))
    stripped = _strip_page_furniture(pages)

    assert stripped[-1].split("\n")[:3] == ["Body text.", "49", "51"]


def test_at_most_one_folio_is_bridged_per_edge() -> None:
    """A bridge is allowed ONCE per edge, so two stacked bare numbers can never both be
    crossed even when furniture sits beyond them. Without this cap a run of numeric
    cells wedged in a furniture block would be eaten one bridge at a time."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 20)]
    # '7' could bridge (furniture '2020 Ed.' inward), but '8' outside it cannot follow.
    pages.append("\n".join(["Body text.", "2020 Ed.", "7", "8", *_FOOTER_ONLY]))
    stripped = _strip_page_furniture(pages)

    assert "8" in stripped[-1].split("\n")  # the second number is never reached
    assert "Body text." in stripped[-1]


def test_a_bare_digit_line_never_lifts_a_key_over_the_ratio_bar() -> None:
    """The bridge contributes no COUNT. Under '#', every bare number in the document
    stacked into one key that scored 75.8-97.5% at an edge in every SSO document —
    which is what made the collapse lethal. Exact keys cannot pool: 20 distinct folios
    score 1/20 = 5% each, so no bare number is furniture on its own evidence."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 21)]
    ratios = _furniture_ratios([p.split("\n") for p in pages])

    assert "#" not in ratios  # the key does not exist any more
    for page_no in range(1, 21):
        assert ratios[str(page_no)] == pytest.approx(0.05)
    # ...yet the folio is still removed, because furniture encloses it.
    assert all(str(i) not in _strip_page_furniture(pages)[i - 1].split("\n") for i in range(1, 21))


# -- the hard constraint: page_offsets must keep telling the truth -------------


@pytest.mark.parametrize(
    "norm_pages",
    [
        ["alpha", "bravo", "charlie"],
        ["", "bravo", "charlie"],  # a source-blank page
        ["alpha", "", "charlie"],
        ["alpha", "bravo", ""],
        ["", "", ""],
        ["solo"],
    ],
)
def test_join_pages_offsets_are_exact(norm_pages: list[str]) -> None:
    """offsets[i] must be the char index where page i actually starts."""
    text, offsets = _join_pages(norm_pages)
    assert len(offsets) == len(norm_pages)
    for i, page_text in enumerate(norm_pages):
        if page_text:
            assert text[offsets[i] : offsets[i] + len(page_text)] == page_text


def test_a_blank_page_cannot_shift_its_neighbours_locators() -> None:
    """pages = ['', 'bravo', 'charlie']. If a blank page were left in the join it would
    inject a 4-newline run; _normalise_whitespace would collapse it and 'bravo' would
    report as page 1 (truth: page 2) — a whole-page misattribution on a scored
    citation-fidelity feature."""
    text, offsets = _join_pages(["", "bravo", "charlie"])

    assert text == "bravo\n\ncharlie"  # no leading "\n\n" left behind
    doc = Document(
        id="d",
        country="SG",
        source_url="https://x/multi.pdf",
        doc_type=DocumentType.PDF_NATIVE,
        text=text,
        page_count=3,
        page_offsets=offsets,
    )
    assert doc.page_for_offset(text.index("bravo")) == 2
    assert doc.page_for_offset(text.index("charlie")) == 3


@pytest.mark.parametrize(
    "norm_pages",
    [
        ["alpha", "bravo"],
        ["", "bravo", "charlie"],
        ["alpha", "", "charlie"],
        ["alpha", "bravo", ""],
        ["", "", ""],
    ],
)
def test_join_is_a_fixed_point_of_normalise_whitespace(norm_pages: list[str]) -> None:
    """Defence in depth. The `page_offsets is None` guard in extract() is what keeps
    the joined text from being re-normalised under its own offsets. This test makes
    the join survive even if that guard is ever dropped by a refactor: renormalising
    is a no-op, so the offsets cannot silently shift."""
    text, _ = _join_pages(norm_pages)
    assert _normalise_whitespace(text) == text


def test_stripping_preserves_page_offsets_end_to_end() -> None:
    """The whole point: after stripping, a provision's char offset must still resolve
    to the page it was really printed on."""
    pages = [_sso_page(i, _provision(i)) for i in range(1, 13)]
    doc = _pages_doc(pages)

    assert "Informal Consolidation" not in doc.text
    for i in range(1, 13):
        marker = _provision(i)
        assert doc.text.count(marker) == 1
        assert doc.page_for_offset(doc.text.index(marker)) == i


def test_ratio_bar_sits_between_real_law_and_furniture() -> None:
    """Pin _FURNITURE_MIN_RATIO — the one constant the whole design leans on.

    Every other test in this file passes with the bar mutated anywhere in
    0.0..1.0, because they are decided by the slot budget and contiguity rather
    than by recurrence. So the value was completely unguarded: a reviewer mutated
    it to 0.25 and all 51 furniture tests stayed green. It is asserted here
    explicitly, as a range so the intent survives a deliberate re-tune.

    Measured on the real cached corpus (5 statute PDFs, 1,035 pages):
      * highest recurring REAL-LAW key  — '[36/2014]' (Companies Act):  24.1%
        (line-level real-law ceiling across the corpus:                 37.1%)
      * lowest true FURNITURE key:                                      74.2%
    The bar must sit in that open space. Empirically the corpus tolerates down to
    ~0.25 with no extra non-furniture removals; at 0.2 the real-law line
    '[36/2014]' starts being deleted from CoA1967. Above ~0.75, real furniture
    starts surviving.
    """
    assert 0.5 <= _FURNITURE_MIN_RATIO <= 0.74
