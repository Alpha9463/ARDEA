"""Legal cross-reference extraction (drives reference-chasing)."""

from __future__ import annotations

from ardea.domain.references import extract_references, normalize_reference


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
