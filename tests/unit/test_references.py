"""Legal cross-reference extraction (drives reference-chasing)."""

from __future__ import annotations

from ardea.domain.references import (
    cite_ref,
    extract_references,
    non_operative_reason,
    normalize_reference,
    paragraph_marker,
)

# A realistic PDPA-style Section 21 as it appears in the running SOURCE text: a
# multi-subsection provision whose subsection openers "(1)".."(5)" each start a line.
_SECTION_21_SOURCE = (
    "Access and correction\n"
    "21.—(1) Subject to subsections (2), (3) and (4), on request of an individual, "
    "an organisation must provide that individual with the personal data.\n"
    "(2) An organisation is not required to provide access under subsection (1) in "
    "respect of certain matters.\n"
    "[40/2020]\n"
    "(4) An organisation must not inform any individual under subsection (1)(b) that "
    "the organisation has disclosed personal data about the individual to a "
    "prescribed law enforcement agency.\n"
    "[40/2020]\n"
    "(5) If an organisation is able to provide the individual with the data, it must "
    "do so.\n"
)


def test_detects_named_regulation_with_year() -> None:
    text = (
        "The requirements are those prescribed in the Personal Data Protection "
        "(Transfer) Regulations 2021, which set out the conditions."
    )
    refs = extract_references(text)
    assert "Personal Data Protection (Transfer) Regulations 2021" in refs


def test_detects_act_and_act_number() -> None:
    text = "Made under the Personal Data Protection Act 2012 (Act 26 of 2012)."
    refs = extract_references(text)
    assert "Personal Data Protection Act 2012" in refs
    assert "Act 26 of 2012" in refs


def test_rejects_bare_self_references() -> None:
    text = "An organisation must comply with this Act and the Act generally."
    refs = extract_references(text)
    assert all(r.lower() != "this act" and r.lower() != "the act" for r in refs)


def test_deduplicates_case_insensitively() -> None:
    text = "the Cybersecurity Act 2018 ... the Cybersecurity Act 2018 again"
    refs = extract_references(text)
    assert refs.count("Cybersecurity Act 2018") == 1


def test_normalize_reference() -> None:
    assert normalize_reference("  Personal Data   Protection  Act 2012 ") == (
        "personal data protection act 2012"
    )


def test_paragraph_marker_reads_the_clauses_own_number() -> None:
    """The paragraph is recovered from the quoted text, not guessed."""
    assert paragraph_marker("—(1) An organisation shall not transfer") == "(1)"
    assert paragraph_marker("82.—(1) Every person carrying on a business") == "(1)"
    assert paragraph_marker("—(2A) Where accounting records are kept") == "(2A)"
    assert paragraph_marker("—(1)(a) a transfer covered by rules") == "(1)(a)"
    # A clause with no leading marker yields nothing rather than inventing one.
    assert paragraph_marker("Where an organisation transfers personal data") == ""
    assert paragraph_marker("") == ""


def test_cite_ref_adds_paragraph_precision_only_when_verifiable() -> None:
    """The template forbids a bare 'Art. 26'; precision must come from the source."""
    assert cite_ref("Section 26", "—(1) An organisation shall not transfer") == "Section 26(1)"
    assert cite_ref("Section 129", "—(3) Subsection (1) shall not apply") == "Section 129(3)"
    # The clause restating its OWN number, in agreement with the ref, is fine.
    assert cite_ref("Section 82", "82.—(1) Every person carrying on a business") == "Section 82(1)"
    assert cite_ref("Section 6A", "6A.—(1) something") == "Section 6A(1)"
    # No marker in the clause -> unchanged (never fabricate a paragraph).
    assert cite_ref("Section 27", "Where an organisation transfers data") == "Section 27"
    # Already paragraph-specific (e.g. a TAPED treaty ref) -> untouched.
    assert cite_ref("Article 14.11", "Each Party shall allow the transfer") == "Article 14.11"
    assert cite_ref("", "—(1) anything") == ""


def test_cite_ref_refuses_when_the_clause_contradicts_the_chunk_label() -> None:
    """A leading section number that DISAGREES with the ref is disconfirming evidence.

    It means the chunk boundary is wrong (a re-typeset/OCR'd header the chunker
    missed), so refining would turn a vague citation into a confidently WRONG one.
    Refuse and keep the honest section-level ref.
    """
    # "26.-(1)" (plain hyphen) is a header the chunker does not split on, so the
    # text lands in the Section 25 chunk. Must NOT export "Section 25(1)".
    assert cite_ref("Section 25", "26.-(1) An organisation shall not transfer") == "Section 25"
    assert cite_ref("Section 129", "130.—(1) Notwithstanding section 129") == "Section 129"
    assert cite_ref("Section 26", "27.—(2) The Commission may by regulation") == "Section 26"
    # 6 != 6A — a letter suffix is part of the section identity.
    assert cite_ref("Section 6", "6A.—(1) something") == "Section 6"


def test_cite_ref_ignores_a_mid_sentence_cross_reference() -> None:
    """A '(1)' inside the prose is a cross-reference, not the clause's own number."""
    assert cite_ref("Section 130", "A transfer under (1) of that Act is exempt") == "Section 130"
    assert cite_ref("Section 130", "Section 129 shall not apply if (1) consent") == "Section 130"


def test_cite_ref_recovers_the_subsection_from_source_context() -> None:
    """Live models quote MID-provision, so the excerpt carries no leading marker.

    The governing subsection is then recovered from the SURROUNDING SOURCE TEXT — the
    nearest line-anchored opener at or before the excerpt — not from the excerpt's own
    (absent) marker. Here the excerpt sits inside subsection (4); the inline "(1)(b)"
    it mentions is a cross-reference and must be ignored.

    On the pre-fix cite_ref (excerpt-only) this stayed bare "Section 21".
    """
    excerpt = "An organisation must not inform any individual under subsection (1)(b) that"
    offset = _SECTION_21_SOURCE.index(excerpt)
    assert (
        cite_ref("Section 21", excerpt, source_text=_SECTION_21_SOURCE, offset=offset)
        == "Section 21(4)"
    )


def test_cite_ref_context_recovery_picks_the_governing_not_the_first_subsection() -> None:
    """An excerpt inside subsection (2) recovers (2), not (1)."""
    excerpt = "An organisation is not required to provide access under subsection (1)"
    offset = _SECTION_21_SOURCE.index(excerpt)
    assert (
        cite_ref("Section 21", excerpt, source_text=_SECTION_21_SOURCE, offset=offset)
        == "Section 21(2)"
    )


def test_cite_ref_stays_bare_when_context_has_no_governing_subsection() -> None:
    """A truly ambiguous excerpt is left bare — never a fabricated paragraph.

    Section 13 has no subsections, so an excerpt drawn from it has no governing "(N)"
    anywhere in its provision; the citation must stay "Section 13".
    """
    source = (
        "Consent required\n"
        "13. An organisation must not, on or after 2 July 2014, collect, use or "
        "disclose personal data about an individual unless the individual consents.\n"
        "14.—(1) An individual has not given consent unless certain conditions are met.\n"
    )
    excerpt = "collect, use or disclose personal data about an individual unless"
    offset = source.index(excerpt)
    assert cite_ref("Section 13", excerpt, source_text=source, offset=offset) == "Section 13"


def test_cite_ref_context_does_not_borrow_a_prior_sections_subsection() -> None:
    """An excerpt in Section 13's body must NOT inherit Section 12's "(3)" marker.

    The recovery is bounded to the excerpt's own provision: with no Section 13 opener
    before the excerpt, the earlier Section 12 subsection is off-limits -> stays bare.
    """
    source = (
        "12.—(3) An organisation must make information available on request.\n"
        "13. An organisation must not collect personal data without consent.\n"
    )
    excerpt = "An organisation must not collect personal data without consent"
    offset = source.index(excerpt)
    assert cite_ref("Section 13", excerpt, source_text=source, offset=offset) == "Section 13"


def test_cite_ref_ignores_a_wrapped_cross_reference_at_a_line_start() -> None:
    """A cross-reference "(N)" that PDF column-wrapping drops onto a line start must
    NOT be taken as the clause's own subsection opener.

    On the pre-fix code the line-anchored opener regex matched the wrapped "(6)" in
    "subject to subsections (4) and\\n(6)," and mis-cited Section 2A(3) as 2A(6); and
    "under\\nsubsection\\n(1)," mis-cited Section 12(4) as 12(1). The governing
    subsection must be recovered correctly, and a genuine mid-provision opener must
    still be recovered.
    """
    src = (
        "2A.—(1) The Minister may prescribe criteria for applications.\n"
        "(3) An application must, subject to subsections (4) and\n"
        "(6), be made in accordance with the prescribed criteria and forms."
    )
    excerpt = "be made in accordance with the prescribed criteria"
    assert (
        cite_ref("Section 2A", excerpt, source_text=src, offset=src.find("be made"))
        == "Section 2A(3)"
    )

    src_ca = (
        "12.—(1) A person must comply with the code.\n"
        "(4) The obligations imposed under\nsubsection\n(1), apply to every provider."
    )
    assert (
        cite_ref(
            "Section 12",
            "apply to every provider",
            source_text=src_ca,
            offset=src_ca.find("apply to every"),
        )
        == "Section 12(4)"
    )

    # A GENUINE mid-provision subsection (followed by operative text, not a comma /
    # connective / cross-reference) is still recovered — the guard only skips wraps.
    src2 = (
        "21.—(1) An organisation shall appoint an officer.\n"
        "(4) The officer must ensure compliance with this Act."
    )
    assert (
        cite_ref(
            "Section 21",
            "must ensure compliance with this Act",
            source_text=src2,
            offset=src2.find("must ensure"),
        )
        == "Section 21(4)"
    )


def test_non_operative_reason_keeps_an_exclusivity_clause() -> None:
    """A paramountcy/exclusivity clause is operative framework evidence, not a short
    title — even though it opens "This Act is the ...".

    Pre-fix, ``_SHORT_TITLE_RE`` matched any "This Act is the ..." and DROPPED it.
    """
    assert (
        non_operative_reason(
            "This Act is the exclusive law governing the processing of personal data, "
            "and no other written law applies to such processing."
        )
        == ""
    )
    # The confirmed-safe controls remain kept ('').
    assert non_operative_reason("This Act is subject to the Constitution.") == ""
    assert non_operative_reason("This Act is binding on the Crown.") == ""
    # A GENUINE short title (names the Act + year) is still flagged.
    assert (
        non_operative_reason("This Act is the Personal Data Protection Act 2012.") == "short_title"
    )


def test_non_operative_reason_keeps_an_all_caps_operative_clause() -> None:
    """An OCR/scanned operative clause can be uppercased; an all-caps line bearing an
    obligation verb is LAW and must be kept, while a verb-less heading is still dropped.

    Pre-fix, the all-caps fallback DROPPED every uppercase line as a heading.
    """
    assert (
        non_operative_reason(
            "NO PERSON SHALL PROCESS PERSONAL DATA WITHOUT THE CONSENT OF THE DATA SUBJECT."
        )
        == ""
    )
    assert non_operative_reason("EVERY DATA USER MUST REGISTER WITH THE COMMISSIONER.") == ""
    # A true heading carries no obligation verb -> still dropped.
    assert non_operative_reason("PART 4 COLLECTION, USE AND DISCLOSURE") == "structural_heading"
    assert non_operative_reason("PRELIMINARY") == "structural_heading"


def test_non_operative_reason_flags_boilerplate_but_keeps_operative_text() -> None:
    """Only robust, standard drafting forms are flagged; operative prose is kept."""
    assert (
        non_operative_reason("This Act is the Personal Data Protection Act 2012.") == "short_title"
    )
    assert (
        non_operative_reason("This Act may be cited as the Personal Data Protection Act 2012")
        == "short_title"
    )
    assert (
        non_operative_reason("An Act to govern the collection, use and disclosure of personal data")
        == "long_title"
    )
    assert (
        non_operative_reason("Act 26 of 2012 — Personal Data Protection Act 2012")
        == "citation_header"
    )
    assert (
        non_operative_reason(
            "PART 4\nCOLLECTION, USE AND DISCLOSURE OF PERSONAL DATA\nDivision 1 — Consent"
        )
        == "structural_heading"
    )
    assert non_operative_reason("PART IXB OFFENCES AFFECTING PERSONAL DATA") == "structural_heading"
    assert (
        non_operative_reason("FIRST SCHEDULE Section 17(1) and Fifth Schedules")
        == "structural_heading"
    )
    assert non_operative_reason("PERSONAL DATA PROTECTION") == "structural_heading"
    # A leading section marker does not hide the boilerplate behind it.
    assert non_operative_reason("1. This Act is the Cybersecurity Act 2018.") == "short_title"

    # Operative provisions — kept (empty string), including the short-title section's
    # ACTUAL numbered clause and consent/retention requirements.
    assert (
        non_operative_reason("13. An organisation must not, on or after 2 July 2014, collect") == ""
    )
    assert non_operative_reason("14.—(1) An individual has not given consent under this Act") == ""
    assert (
        non_operative_reason("26.—(1) An organisation shall not transfer any personal data") == ""
    )
    assert (
        non_operative_reason("The minimum retention period for such records is seven years") == ""
    )
    assert non_operative_reason("Personal Data Protection Act") == ""  # mixed case -> not flagged
    assert non_operative_reason("") == ""
