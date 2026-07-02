"""Rubric-pinning tests — P6/P7 levels, polarity and weights vs the published spec.

Pins every Pillar 6 / Pillar 7 indicator 1:1 against its OWN source so future
edits to ``configs/indicators.yaml`` cannot silently drift (issue #48):

* ``guide``    -> ESCAP RDTII 2.1 Guide, chapter 3 (scoring text pp. 50-62,
                  weights in figures 17 and 19).
* ``template`` -> OUTPUT_TEMPLATE_31MAY.xlsx "Indicator Reference" sheet — a
                  knowingly DIFFERENT (GDPR-style) definition set that carries
                  no scoring rubric or weights of its own.

Polarity throughout the guide profile: '0' = open / simplified regime,
'1' = heavily regulated / restrictive (RDTII scores run from 0 = low
compliance cost to 1 = high compliance cost).
"""

from __future__ import annotations

import pytest

from ardea.config import find_repo_root, load_indicator_registry
from ardea.domain.models import Pillar

# --------------------------------------------------------------------------
# Guide profile: code -> (rdtii_number, name, weight, {level: substrings}).
# The substrings pin the operative wording of each rubric level to the guide
# so the level SEMANTICS (not just the key set) cannot drift.
# --------------------------------------------------------------------------
GUIDE_RUBRIC: dict[str, tuple[str, str, float, dict[str, tuple[str, ...]]]] = {
    # Guide p. 50: personal/horizontal (or 2+ requirements / multi-economy) -> 1.
    "P6-I1": (
        "6.1",
        "Ban and local processing requirements",
        0.38,
        {
            "1": ("personal data OR applies horizontally",),
            "0.5": ("non-personal data",),
            "0": ("transferred freely",),
        },
    ),
    # Guide p. 51: same graded metric as 6.1 (minus the economy-count feature).
    "P6-I2": (
        "6.2",
        "Local storage requirements",
        0.12,
        {
            "1": ("personal data OR applies horizontally",),
            "0.5": ("non-personal data",),
            "0": ("transferred freely",),
        },
    ),
    # Guide p. 52: binary — "at least one infrastructure requirement" -> 1.
    "P6-I3": (
        "6.3",
        "Infrastructure requirements",
        0.31,
        {
            "1": ("At least one infrastructure requirement",),
            "0": ("No infrastructure requirement",),
        },
    ),
    # Guide p. 53: personal data (any scope) OR horizontal -> 1; no condition -> 0.
    "P6-I4": (
        "6.4",
        "Conditional flow regimes",
        0.12,
        {
            "1": ("personal data (any scope) OR applies horizontally",),
            "0.5": ("non-personal data",),
            "0": ("No condition",),
        },
    ),
    # Guide p. 55: NO binding agreement (or mixed legalization) -> 1.
    "P6-I5": (
        "6.5",
        "Not in an agreement with binding commitments on data transfer",
        0.08,
        {
            "1": ("NO binding agreement", "mixed legalization"),
            "0": ("at least one binding agreement",),
        },
    ),
    # Guide p. 58: no framework -> 1; sectoral -> 0.5; comprehensive -> 0.
    "P7-I1": (
        "7.1",
        "Lack of comprehensive legal framework for data protection",
        0.31,
        {
            "1": ("No comprehensive data-protection framework",),
            "0.5": ("specific sectors",),
            "0": ("cross-sectoral",),
        },
    ),
    # Guide p. 59: none -> 1; non-dedicated and/or dedicated-sectoral -> 0.5.
    "P7-I2": (
        "7.2",
        "Lack of dedicated legal framework for cybersecurity",
        0.31,
        {
            "1": ("No cybersecurity legal framework",),
            "0.5": ("Non-dedicated framework",),
            "0": ("across all sectors",),
        },
    ),
    # Guide p. 60: MINIMUM period specified -> 1; "as long as necessary" -> 0.
    "P7-I3": (
        "7.3",
        "Minimum period of data retention requirements",
        0.16,
        {
            "1": ("minimum data-retention period is specified",),
            "0": ("without a specified minimum period",),
        },
    ),
    # Guide p. 61: FOUR levels — DPO(+DPIA) horizontal 1 / sectoral 0.5 /
    # DPIA-only 0.25 / none 0.
    "P7-I4": (
        "7.4",
        "Data Protection Impact Assessment or Data Protection Officer requirements",
        0.06,
        {
            "1": ("DPO", "horizontally across all sectors"),
            "0.5": ("specific sector",),
            "0.25": ("Only DPIA",),
            "0": ("No requirement",),
        },
    ),
    # Guide p. 62: binary — access without independent judicial authorization -> 1.
    "P7-I5": (
        "7.5",
        "Requirements to allow government access to personal data",
        0.16,
        {
            "1": ("without independent judicial authorization",),
            "0": ("No such requirement",),
        },
    ),
}

# --------------------------------------------------------------------------
# Template profile: code -> (name, definition), verbatim from the
# OUTPUT_TEMPLATE_31MAY.xlsx "Indicator Reference" sheet.
# --------------------------------------------------------------------------
TEMPLATE_REFERENCE: dict[str, tuple[str, str]] = {
    "P6-I1": (
        "General prohibition / restriction",
        "Does the law restrict cross-border transfer of personal data as a default?",
    ),
    "P6-I2": (
        "Adequacy standard",
        "Can data be transferred to countries deemed to have adequate protection?",
    ),
    "P6-I3": (
        "Contractual safeguards",
        "Are standard contractual clauses or binding corporate rules accepted as transfer mechanisms?",
    ),
    "P6-I4": (
        "Consent exception",
        "Can transfer proceed with individual consent?",
    ),
    "P6-I5": (
        "Other exceptions",
        "What other lawful bases permit cross-border transfer (vital interests, public interest, etc.)?",
    ),
    "P7-I1": (
        "Legal basis for processing",
        "Does the law require a lawful basis for collecting/processing personal data?",
    ),
    "P7-I2": (
        "Purpose limitation",
        "Is data restricted to the purpose for which it was collected?",
    ),
    "P7-I3": (
        "Data subject rights",
        "Do individuals have rights to access, correct, or delete their data?",
    ),
    "P7-I4": (
        "Data breach notification",
        "Is there a mandatory data breach notification requirement?",
    ),
    "P7-I5": (
        "Enforcement & penalties",
        "Is there a supervisory authority and penalty regime?",
    ),
}


def test_guide_profile_has_exactly_the_ten_rdtii_indicators() -> None:
    reg = load_indicator_registry("guide")
    assert set(reg.codes()) == set(GUIDE_RUBRIC)


@pytest.mark.parametrize("code", sorted(GUIDE_RUBRIC))
def test_guide_rubric_levels_weight_and_wording_pinned(code: str) -> None:
    """Each guide indicator's number, name, weight, level keys and level wording."""
    rdtii_number, name, weight, levels = GUIDE_RUBRIC[code]
    spec = load_indicator_registry("guide").get(code)
    assert spec is not None
    assert spec.rdtii_number == rdtii_number
    assert spec.name == name
    assert spec.weight == weight
    assert set(spec.scoring) == set(levels), f"{code}: scoring levels drifted"
    for level, substrings in levels.items():
        for substring in substrings:
            assert (
                substring in spec.scoring[level]
            ), f"{code} level {level!r} no longer says {substring!r}: {spec.scoring[level]!r}"


def test_guide_weights_match_published_figures() -> None:
    """Figure 17: 38/12/31/12/8 (published values; score_pillar normalises).

    Figure 19: 31/31/16/6/16, which sums to exactly 1.
    """
    reg = load_indicator_registry("guide")
    p6 = {s.code: s.weight for s in reg.for_pillar(Pillar.CROSS_BORDER)}
    p7 = {s.code: s.weight for s in reg.for_pillar(Pillar.DOMESTIC)}
    assert p6 == {"P6-I1": 0.38, "P6-I2": 0.12, "P6-I3": 0.31, "P6-I4": 0.12, "P6-I5": 0.08}
    assert p7 == {"P7-I1": 0.31, "P7-I2": 0.31, "P7-I3": 0.16, "P7-I4": 0.06, "P7-I5": 0.16}
    assert sum(w for w in p7.values() if w) == pytest.approx(1.0)


def test_guide_polarity_absence_indicators_named_lack_of() -> None:
    """7.1/7.2 invert (finding a framework scores LOW); the scorer keys off the
    'Lack of ...' name prefix, so pin that naming for exactly those two."""
    reg = load_indicator_registry("guide")
    lack = {s.code for s in reg.all() if s.name.lower().startswith("lack of")}
    assert lack == {"P7-I1", "P7-I2"}


def test_guide_seven_four_is_a_four_level_scale() -> None:
    """7.4 (guide p. 61): DPO or DPO+DPIA horizontal -> 1, sectoral -> 0.5,
    DPIA-only -> 0.25, none -> 0."""
    spec = load_indicator_registry("guide").get("P7-I4")
    assert spec is not None
    assert set(spec.scoring) == {"1", "0.5", "0.25", "0"}
    assert "DPO" in spec.scoring["1"]
    assert "DPIA" in spec.scoring["0.25"] and "no DPO" in spec.scoring["0.25"]


def test_guide_seven_three_scores_minimum_not_maximum_retention() -> None:
    """7.3 (guide p. 60 + fn. 35-36): a specified MINIMUM period scores 1;
    maximum-period rules ('as long as necessary') score 0; a permanent
    retention requirement counts as a minimum and scores 1."""
    spec = load_indicator_registry("guide").get("P7-I3")
    assert spec is not None
    assert "minimum" in spec.scoring["1"].lower()
    assert "as long as necessary" in spec.scope_notes
    assert "maximum-period rules are not scored" in spec.scope_notes
    assert "permanent-retention requirement counts as a minimum -> 1" in spec.scope_notes


def test_guide_sources_pinned_only_p6_i5_is_third_party() -> None:
    """6.5 is sourced from the TAPED dataset (guide p. 55), not statutes."""
    reg = load_indicator_registry("guide")
    third_party = {s.code for s in reg.all() if s.source == "third_party"}
    assert third_party == {"P6-I5"}


def test_template_profile_pinned_to_indicator_reference_sheet() -> None:
    """Template names/definitions are verbatim from the sheet; the sheet defines
    no rubric or weights, so none may creep in from the guide profile."""
    reg = load_indicator_registry("template")
    assert set(reg.codes()) == set(TEMPLATE_REFERENCE)
    for code, (name, definition) in TEMPLATE_REFERENCE.items():
        spec = reg.get(code)
        assert spec is not None
        assert spec.name == name
        assert spec.definition.strip() == definition
        assert spec.scoring == {}, f"{code}: template profile must not carry a rubric"
        assert spec.weight is None, f"{code}: template profile must not carry weights"
        assert spec.source == "regulatory"


def test_template_pins_match_the_sheet_when_organiser_file_present() -> None:
    """Cross-check TEMPLATE_REFERENCE against the real Indicator Reference sheet
    (untracked organiser file; skipped when absent, e.g. on a fresh clone)."""
    openpyxl = pytest.importorskip("openpyxl")
    tmpls = sorted(
        (find_repo_root() / "Round 1 Submission Templates").glob("OUTPUT_TEMPLATE*.xlsx")
    )
    if not tmpls:
        pytest.skip("official template xlsx not present (untracked organiser file)")
    ws = openpyxl.load_workbook(tmpls[0], read_only=True)["Indicator Reference"]
    rows = {
        row[0]: (row[1], row[2])
        for row in ws.iter_rows(values_only=True)
        if row and row[0] in TEMPLATE_REFERENCE
    }
    assert rows == TEMPLATE_REFERENCE


def test_default_profile_is_guide() -> None:
    assert load_indicator_registry().profile == "guide"
