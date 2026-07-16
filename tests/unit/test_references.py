"""Legal cross-reference extraction (drives reference-chasing)."""

from __future__ import annotations

from ardea.domain.references import (
    cite_ref,
    extract_references,
    normalize_reference,
    paragraph_marker,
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
    # No marker in the clause -> unchanged (never fabricate a paragraph).
    assert cite_ref("Section 27", "Where an organisation transfers data") == "Section 27"
    # Already paragraph-specific (e.g. a TAPED treaty ref) -> untouched.
    assert cite_ref("Article 14.11", "Each Party shall allow the transfer") == "Article 14.11"
    assert cite_ref("", "—(1) anything") == ""


def test_cite_ref_ignores_a_mid_sentence_cross_reference() -> None:
    """'(1)' inside the prose is a cross-reference, not the clause's own number."""
    assert cite_ref("Section 130", "Section 129 shall not apply if (1) consent") == "Section 130"
