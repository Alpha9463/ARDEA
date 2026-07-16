"""Document-level binding classifier — heuristic + LLM fail-safe.

The heuristic cases key on the ACTUAL titles/URLs/masthead text ARDEA extracts from
the real cached documents that produced the live leaks, so a regression in title
extraction or the marker lists is caught here directly.
"""

from __future__ import annotations

import pytest

from ardea.adapters.binding import HeuristicBindingClassifier, LlmBindingClassifier
from ardea.domain.models import Binding
from ardea.ports import LlmUsage

H = HeuristicBindingClassifier()


# (title, url, text, expected) — the four live leaks + four statutes, using the
# real title/url/masthead each extracts to. Cf. data/outputs/{AU_P7,MY_P6,MY_P7}.
LEAKS = [
    (
        "2023-2030",
        "https://www.homeaffairs.gov.au/cyber-security-subsite/files/2023-cyber-security-strategy.pdf",
        "2023-2030\nAustralian Cyber\nSecurity Strategy",
    ),
    (
        "Strengthening Australia's cyber security regulations and incentives",
        "https://www.homeaffairs.gov.au/reports-and-pubs/files/strengthening-australia-cyber-security-regulations-discussion-paper.pdf",
        "Strengthening Australia's cyber\nsecurity regulations and incentives\nA call for views",
    ),
    (
        "PERSONAL DATA PROTECTION GUIDELINES NO.: 3/2025",
        "https://www.pdp.gov.my/ppdpv1/wp-content/uploads/2025/08/GP_CBPDT_EN-1.pdf",
        "PERSONAL DATA PROTECTION GUIDELINES NO.: 3/2025\n\nCROSS BORDER PERSONAL DATA TRANSFER",
    ),
    (
        # The extractor truncates this title at "Code" (drops "of Practice"); the
        # genre survives only in the masthead, split across two lines.
        "The Personal Data Protection Code",
        "https://www.pdp.gov.my/ppdpv1/wp-content/uploads/2024/07/KOD-TATA-AMALAN-PDP-EN.pdf",
        "0\n\nTHE PERSONAL DATA\nPROTECTION CODE\nOF PRACTICE\n\nFor Licensees\nUnder The",
    ),
]

STATUTES = [
    ("Privacy Act 1988", "https://www.legislation.gov.au/C2004A03712/latest", "Privacy Act 1988"),
    (
        "Personal Data Protection Act 2012",
        "https://sso.agc.gov.sg/Act/PDPA2012?ViewType=Pdf",
        "PERSONAL DATA PROTECTION ACT 2012",
    ),
    (
        "Personal Data Protection Act 2010",
        "https://lom.agc.gov.my/ilims/upload/portal/akta/LOM/EN/Act%20709%2014%206%202016.pdf",
        "LAWS OF MALAYSIA\nAct 709\nPERSONAL DATA PROTECTION\nACT 2010",
    ),
    (
        "Cyber Security Act 2024",
        "https://lom.agc.gov.my/ilims/upload/portal/akta/outputaktap/2177706_BI/Act%20854.pdf",
        "LAWS OF MALAYSIA\nAct 854\nCYBER SECURITY ACT 2024",
    ),
]


@pytest.mark.parametrize(("title", "url", "text"), LEAKS)
def test_non_binding_documents_demote_to_guidance(title: str, url: str, text: str) -> None:
    assert H.classify(title=title, url=url, text=text).binding is Binding.GUIDANCE


@pytest.mark.parametrize(("title", "url", "text"), STATUTES)
def test_statutes_stay_binding(title: str, url: str, text: str) -> None:
    assert H.classify(title=title, url=url, text=text).binding is Binding.BINDING


def test_primary_law_url_wins_and_reports_structural_reason() -> None:
    j = H.classify(
        title="Personal Data Protection Act 2012",
        url="https://sso.agc.gov.sg/Act/PDPA2012",
        text="",
    )
    assert j.binding is Binding.BINDING
    assert j.reason == "primary_law_url"


def test_strong_marker_is_checked_before_the_primary_law_url() -> None:
    """A guidance PDF a portal serves on a primary-law path (/akta/, /Act/) must NOT
    be cited as law: the strong genre marker in its title is checked BEFORE the URL
    rule, since no statute short title carries a pure-genre word.

    Pre-fix the URL rule short-circuited first, returning BINDING(primary_law_url).
    """
    j = H.classify(
        title="Personal Data Protection Guidelines on Cross-Border Transfer",
        url="https://lom.agc.gov.my/en/akta/GP_CBPDT_EN.pdf",
        text="",
    )
    assert j.binding is Binding.GUIDANCE
    assert j.reason.startswith("strong_marker")


def test_statute_named_code_is_not_mistaken_for_code_of_practice() -> None:
    """C4 disambiguation: a real statute called '... Code' (Penal Code, Criminal
    Procedure Code) must NOT be demoted just because its title contains 'Code'."""
    for title in ("Penal Code", "Criminal Procedure Code", "Companies Code"):
        j = H.classify(
            title=title, url="https://laws.gov.zz/library/doc.pdf", text=f"{title}\nChapter 1"
        )
        assert j.binding is not Binding.GUIDANCE, f"{title!r} wrongly demoted"


def test_general_across_economies_not_hardcoded() -> None:
    # A made-up economy's Act page on an /act/ path is BINDING purely structurally.
    assert (
        H.classify(
            title="Data Protection Act 2021", url="https://laws.gov.zz/act/DPA2021", text=""
        ).binding
        is Binding.BINDING
    )
    # A "National Cybersecurity Strategy" anywhere is guidance.
    assert (
        H.classify(
            title="National Cybersecurity Strategy 2025",
            url="https://cyber.gov.zz/strategy.pdf",
            text="",
        ).binding
        is Binding.GUIDANCE
    )


def test_soft_marker_demotes_only_without_a_statute_anchor() -> None:
    # A bare "policy framework" with no instrument anchor -> guidance.
    assert (
        H.classify(
            title="Data Sharing Policy Framework", url="https://x.gov.zz/policy.pdf", text=""
        ).binding
        is Binding.GUIDANCE
    )
    # ...but a genuine statute whose short title happens to contain "framework" is
    # protected by its statute anchor ("Act 2020") and stays BINDING, not demoted.
    assert (
        H.classify(
            title="National Data Framework Act 2020",
            url="https://x.gov.zz/library/ndfa.pdf",
            text="National Data Framework Act 2020",
        ).binding
        is not Binding.GUIDANCE
    )


# --------------------------- LLM adapter: fail-safe --------------------------
class _RaisingLlm:
    model_id = "raiser"

    def structured_generate(self, *, system, prompt, schema):
        raise RuntimeError("simulated provider outage / truncated response")


class _LabelLlm:
    """Returns a fixed structured label, and records that it was called."""

    model_id = "labeler"

    def __init__(self, label: str):
        self.label = label
        self.calls = 0

    def structured_generate(self, *, system, prompt, schema):
        self.calls += 1
        return {"label": self.label, "reason": "test"}, LlmUsage(model=self.model_id)


def test_llm_classifier_falls_back_to_heuristic_on_error() -> None:
    """C2: a bad/empty/unparseable model response must fall back to the HEURISTIC,
    never crash and never resolve to an unconditional BINDING."""
    clf = LlmBindingClassifier(_RaisingLlm(), heuristic=H)
    # The heuristic backstop still demotes the strategy paper despite the LLM error.
    j = clf.classify(
        title="National Cyber Security Strategy", url="https://c.gov.zz/s.pdf", text=""
    )
    assert j.binding is Binding.GUIDANCE


def test_llm_primary_law_url_short_circuits_without_calling_model() -> None:
    """A structural primary-law URL is a hard fact: the model is never consulted, so
    a hallucinating model can never drop a real statute reached on a law portal."""
    llm = _LabelLlm("non_binding")  # would demote if consulted
    clf = LlmBindingClassifier(llm, heuristic=H)
    j = clf.classify(title="Privacy Act 1988", url="https://sso.agc.gov.sg/Act/PDPA2012", text="")
    assert j.binding is Binding.BINDING
    assert llm.calls == 0


def test_llm_label_is_honoured_for_the_ambiguous_middle() -> None:
    # No structural signal in title/url -> the model's label decides.
    demote = LlmBindingClassifier(_LabelLlm("non_binding"), heuristic=H)
    keep = LlmBindingClassifier(_LabelLlm("binding"), heuristic=H)
    args = {"title": "Some Government Notice", "url": "https://x.gov.zz/notice", "text": "body"}
    assert demote.classify(**args).binding is Binding.GUIDANCE
    assert keep.classify(**args).binding is Binding.BINDING


def test_entity_name_words_do_not_drop_a_real_statute() -> None:
    """A strong-marker word inside an ENTITY NAME must not demote a real statute.

    "National Economic Advisory Council Act 2009" is a genuine Act; "advisory" is
    part of the council's name, and the title carries an "Act 2009" anchor. The
    adversarial reviewer found the old code demoted it to GUIDANCE (advisory was an
    un-gated STRONG marker), silently dropping real law off-portal. Name-collidable
    words are now anchor-gated soft markers, so a statute anchor protects them.
    """
    for title in (
        "National Economic Advisory Council Act 2009",
        "Financial Advisory and Intermediary Services Act 2002",
        "Law Reform Circular Act 1998",
    ):
        judged = H.classify(title=title, url="https://laws.gov.zz/library/x.pdf", text=title)
        assert judged.binding is Binding.BINDING, f"{title} -> {judged}"


def test_pure_genre_words_still_demote_even_when_a_title_names_an_act() -> None:
    """Gating the entity-name words must NOT reopen the guidance-about-an-Act leak.

    "guidance"/"guideline"/"strategy" are pure genre words a statute short title
    never carries, so they stay STRONG and demote regardless of an Act reference.
    """
    for title in (
        "Guidance on the Privacy Act 1988",
        "Guidelines under the Personal Data Protection Act 2010",
        "A Strategy for Implementing the Cyber Security Act 2024",
    ):
        judged = H.classify(title=title, url="https://oaic.gov.zz/x.pdf", text=title)
        assert judged.binding is Binding.GUIDANCE, f"{title} -> {judged}"
