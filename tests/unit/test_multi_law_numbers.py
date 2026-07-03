"""#68 — a consolidated multi-instrument row carries EVERY statute number.

When the same provision is cited from an Act and its subsidiary Regulation, the
merged row already lists both laws + URLs; the official "Law Number / Ref" cell
must list both refs too (" ; "-joined, like the template's own "Act 709,
B.E. 2562" multi-ref example), not just the first instrument's number.
"""

from __future__ import annotations

from ardea.domain.models import OFFICIAL_COLUMNS, DiscoveryTag, OutputRow
from ardea.pipeline.runner import _merge_sources

_COL = {name: i for i, name in enumerate(OFFICIAL_COLUMNS)}


def _row(law: str, num: str, url: str) -> OutputRow:
    return OutputRow(
        economy="MY",
        law_name=law,
        law_number=num,
        indicator_id="P6-I1",
        article_section="Section 129",
        discovery_tag=DiscoveryTag.KNOWN,
        verbatim_snippet="shall not transfer personal data outside Malaysia",
        source_url=url,
    )


def test_merge_folds_both_law_numbers_into_the_official_cell() -> None:
    act = _row("Personal Data Protection Act 2010", "Act 709", "https://lom.agc.gov.my/akta/Act709")
    reg = _row(
        "Personal Data Protection Regulations 2013",
        "P.U.(A) 335/2013",
        "https://lom.agc.gov.my/akta/PUA-335-2013",
    )
    _merge_sources(act, reg)
    cells = act.as_official_row()
    assert cells[_COL["Law Number / Ref"]] == "Act 709 ; P.U.(A) 335/2013"
    assert "Personal Data Protection Regulations 2013" in cells[_COL["Law Name"]]


def test_single_instrument_row_renders_its_scalar_number() -> None:
    row = _row("Personal Data Protection Act 2010", "Act 709", "https://lom.agc.gov.my/akta/Act709")
    assert row.as_official_row()[_COL["Law Number / Ref"]] == "Act 709"


def test_numberless_instruments_stay_blank() -> None:
    row = _row("Some Directive", "", "https://example.gov.my/x")
    assert row.as_official_row()[_COL["Law Number / Ref"]] == ""


def test_merge_dedupes_identical_numbers() -> None:
    a = _row("Act A 2010", "Act 709", "https://a.gov.my/1")
    b = _row("Act A 2010 (Revised)", "Act 709", "https://a.gov.my/2")
    _merge_sources(a, b)
    assert a.as_official_row()[_COL["Law Number / Ref"]] == "Act 709"
