"""Binding classifier adapters — the DOCUMENT-level primary-law gate.

The authority gate (``adapters/authority``) decides "is this HOST a government law
domain?" — a DOMAIN-level signal. That is too coarse for citation: a strategy
paper, guideline, or code of practice published on a government law domain matches
the host allowlist and, on the old code, was cited AS PRIMARY LAW. Measured on the
live SearXNG run this mis-cited an Australian cyber-security STRATEGY on 78/79
AU-P7 rows, Malaysian data-protection GUIDELINES on 11/14 MY-P6 rows, and a
Malaysian code of practice on 14 MY-P7 rows. For a policy judge, citing a strategy
paper as the law is worse than citing a page header: it is plausible and wrong.

This module refines that verdict at the DOCUMENT level.

* ``HeuristicBindingClassifier`` — deterministic, no-LLM, offline-safe DEFAULT.
  Keys on real structural signals only: primary-law INSTRUMENT url paths as
  BINDING; explicit non-law GENRE words in the title/url/masthead as NON-binding.
  General across economies (not hardcoded to one country), and disambiguates a
  "code of practice"/"code of conduct" from a statute named "... Code" (Penal
  Code, Criminal Procedure Code are real statutes).
* ``LlmBindingClassifier`` — opt-in LLM classifier for the ambiguous middle. It
  fails SAFE: a bad/empty/unparseable model response falls back to the heuristic,
  NEVER to an unconditional BINDING, and a structural primary-law-url match short-
  circuits the model entirely so a real statute is never dropped by a model error.

DIRECTION OF "UNKNOWN" (deliberate, per the precision-over-recall pitch): when a
document is ambiguous the classifier returns UNKNOWN, and the discovery refinement
then KEEPS the gate's verdict rather than demoting. A false BINDING cites a
strategy paper as law (the exact failure we are fixing); a false NON-binding drops
a real statute. So the classifier only ever asserts GUIDANCE on a POSITIVE non-law
signal — never by absence of a positive law signal — and the pipeline only lets it
LOWER authority, never raise it.
"""

from __future__ import annotations

import re

from ardea.domain.models import Binding
from ardea.ports import BindingJudgement

# ---------------------------------------------------------------------------
# Structural BINDING signals — a URL that a primary-law portal serves an enacted
# instrument at. These portal paths carry legislation ONLY (guidance lives on the
# separate data-protection-authority / ministry sites), so a match is a strong,
# country-general primary-law signal. Kept deliberately narrow: only the paths
# that serve the instrument text itself, not portal index / search / "about" pages.
#   /act/ /acts/         consolidated Acts (e.g. sso.agc.gov.sg/Act/…)
#   /akta/               "acts" in Malay (e.g. lom.agc.gov.my/…/akta/…)
#   /sl/ /subsidiary/    subsidiary legislation (regulations/rules/orders — binding)
#   /ordinance(s)/       ordinances
# ---------------------------------------------------------------------------
_PRIMARY_LAW_PATH_RE = re.compile(
    r"/(?:act|acts|akta|sl|subsidiary|ordinance|ordinances)/",
    re.I,
)
# A registered-instrument id in the path — e.g. legislation.gov.au serves the
# Privacy Act at /C2004A03712/ and instruments at /F2020L01234/ (letter, 4-digit
# year, letter, number). This is the Federal Register of Legislation's id scheme
# and, like the paths above, only ever addresses an enacted instrument.
_INSTRUMENT_ID_RE = re.compile(r"/[A-Za-z]\d{4}[A-Za-z]\d+\b")

# ---------------------------------------------------------------------------
# NON-binding GENRE markers. A statute's SHORT TITLE names an instrument type
# ("… Act 2012", "… Regulations 2013"); a policy document's title/url names its
# GENRE ("… Strategy", "… Guidelines", "… Discussion Paper"). We only ever read
# the genre from the TITLE, the URL, or the top-of-document MASTHEAD — never from
# the body, because a statute's body legitimately discusses "guidelines", "codes
# of practice" and "frameworks" all the time, and demoting on a body mention would
# drop real law.
#
# STRONG markers are PURE-GENRE words a real statute's short title never contains,
# so they demote even against an incidental instrument-type word in the same title
# (e.g. a discussion paper that mentions "regulations" is still guidance).
#
# Words that CAN legitimately sit inside a statute's short title — as part of an
# entity name ("National Economic ADVISORY Council Act 2009") — are NOT here; they
# are anchor-gated soft markers below. Keeping "advisory"/"circular"/"handbook" as
# STRONG dropped that real statute (it carries an "Act 2009" anchor). "Guidance on
# the Privacy Act 1988" still demotes, because "guidance" is a pure genre word and
# stays STRONG — so gating the name-collidable words reopens no leak.
_STRONG_MARKER_RE = re.compile(
    r"\b("
    r"strateg(?:y|ies)|guidance|guideline|guidelines|"
    r"code of practice|code of conduct|codes of practice|"
    r"discussion paper|consultation paper|consultation|call for views|"
    r"green paper|white paper|"
    r"explanatory (?:statement|memorandum|note|notes)|"
    r"faq|frequently asked questions"
    r")\b",
    re.I,
)
# "code of practice"/"code of conduct" can be split across masthead lines
# ("… PROTECTION CODE" / "OF PRACTICE"), and the title extractor truncates the
# title at "Code" (dropping "of Practice"), so this multiword phrase is matched
# against the whitespace-collapsed masthead specifically.
_CODE_OF_RE = re.compile(r"\bcode[s]? of (?:practice|conduct)\b", re.I)

# SOFT markers CAN appear in a genuine statute short title ("National Framework
# Act", "… ADVISORY Council Act"), so they demote ONLY when the title carries no
# statute anchor (an instrument-type word bound to a year / number). This is the
# generalisation of the "… Code" disambiguation to every genre word that a real
# short title can contain — including the entity-name words (advisory / circular /
# handbook / …) moved down from STRONG so a statute named for such a body survives.
_SOFT_MARKER_RE = re.compile(
    r"\b(framework|policy|policies|report|reports|plan|plans|"
    r"advisory|circular|handbook|toolkit|roadmap|fact ?sheet|best practices?)\b",
    re.I,
)

# A statute anchor: an instrument-type word bound to a year or number, the shape a
# short title takes ("Act 2012", "Act 709", "Regulations 2013", "Ordinance 1955",
# "Act No. 5"). Its presence means a soft genre word is incidental, not the genre.
_STATUTE_ANCHOR_RE = re.compile(
    r"\b(?:act|ordinance|enactment|decree|code|regulations?|rules|by-?laws?|order)\s+"
    r"(?:no\.?\s*)?\d{1,4}\b",
    re.I,
)
# A bare instrument-type word in the title — the weakest positive law signal, used
# only to report BINDING (never to demote). Bare "code" is included so a statute
# actually named "… Code" (Penal Code) reads as law; "code of practice"/"code of
# conduct" are handled as STRONG markers and are checked first.
_STATUTE_WORD_RE = re.compile(
    r"\b(act|ordinance|enactment|decree|statute|regulations?|by-?laws?|code|rules|order|bill)\b",
    re.I,
)

# How much of the top of the document counts as the "masthead" (title block /
# cover). Kept to the first few non-empty lines so a "code of practice" self-
# declaration on a cover page is seen while body prose is not.
_MASTHEAD_LINES = 6


def _masthead(text: str) -> str:
    """The whitespace-collapsed first few non-empty lines of the document."""
    lines: list[str] = []
    for raw in text.splitlines():
        stripped = " ".join(raw.split())
        if not stripped:
            continue
        lines.append(stripped)
        if len(lines) >= _MASTHEAD_LINES:
            break
    return " ".join(lines)


def _url_words(url: str) -> str:
    """The URL with path/query separators flattened to spaces, lower-cased, so a
    filename like ``2023-cyber-security-strategy.pdf`` yields the word "strategy"
    and ``…-discussion-paper.pdf`` yields "discussion paper"."""
    return re.sub(r"[^a-z0-9]+", " ", url.lower())


class HeuristicBindingClassifier:
    """Deterministic, offline BindingClassifierPort — the no-LLM default.

    Decision order (first match wins), chosen so the offline slices never regress
    and the three live leaks are all blocked:

      1. STRONG non-law genre marker in title/url/masthead -> GUIDANCE. Catches the
         AU strategy + discussion paper, the MY guidelines, and the MY code of
         practice. No real statute SHORT TITLE carries one of these pure-genre words,
         so this is checked BEFORE the URL rule: a guidance PDF that a portal happens
         to serve on a primary-law path (e.g. guidelines uploaded under /akta/) must
         not be cited as law on the strength of its URL alone.
      2. PRIMARY-LAW INSTRUMENT URL  -> BINDING. Every bundled/cached statute is
         served from such a path (sso /Act/ & /SL/, lom /akta/, FRL /C####…/), and
         NONE of the leak documents carry a strong marker, so once (1) has cleared the
         genre documents this rule protects real law without reading a statute's body.
      3. SOFT non-law marker (framework/policy/report/plan) in title/url with NO
         statute anchor in the title -> GUIDANCE.
      4. A bare instrument-type word in the title -> BINDING.
      5. otherwise -> UNKNOWN (the pipeline then keeps the gate's verdict).
    """

    def classify(self, *, title: str, url: str, text: str) -> BindingJudgement:
        title_l = (title or "").lower()
        url_words = _url_words(url or "")
        title_url = f"{title_l} {url_words}"

        # 1. Strong genre marker in the title/url, or a "code of practice/conduct"
        #    self-declaration in the masthead (the title extractor truncates at
        #    "Code", so the masthead is where the full genre survives). Checked FIRST,
        #    before the URL rule, because no statute short title carries a pure-genre
        #    word — so a guidance doc on a primary-law URL path is still demoted.
        strong = _STRONG_MARKER_RE.search(title_url)
        if strong is None:
            strong = _CODE_OF_RE.search(_masthead(text or ""))
        if strong is not None:
            marker = strong.group(0).strip().lower()
            return BindingJudgement(
                Binding.GUIDANCE, reason=f"strong_marker:{marker}", confidence=0.9
            )

        # 2. Structural primary-law instrument URL — protect real law (no strong
        #    genre marker present, so this is a genuine enacted instrument).
        if _PRIMARY_LAW_PATH_RE.search(url or "") or _INSTRUMENT_ID_RE.search(url or ""):
            return BindingJudgement(Binding.BINDING, reason="primary_law_url", confidence=0.9)

        # 3. Soft genre marker, only when the title is not a statute short title.
        soft = _SOFT_MARKER_RE.search(title_url)
        if soft is not None and not _STATUTE_ANCHOR_RE.search(title_l):
            return BindingJudgement(
                Binding.GUIDANCE, reason=f"soft_marker:{soft.group(0).lower()}", confidence=0.7
            )

        # 4. A bare instrument-type word in the title reads as primary law.
        if _STATUTE_WORD_RE.search(title_l):
            return BindingJudgement(Binding.BINDING, reason="statute_word", confidence=0.7)

        # 5. No positive signal either way — stay UNKNOWN so the pipeline keeps the
        #    gate's verdict rather than dropping a possibly-real statute.
        return BindingJudgement(Binding.UNKNOWN, reason="no_signal", confidence=0.0)


# ---------------------------------------------------------------------------
# Opt-in LLM classifier (ARDEA_BINDING=llm). NEVER the offline default.
# ---------------------------------------------------------------------------
_LLM_SYSTEM = (
    "You are a legal-source triage classifier for the ESCAP RDTII framework. "
    "You decide whether ONE government-published document is PRIMARY LEGISLATION "
    "that may be cited as legal authority, or a NON-BINDING document that may only "
    "be used as context.\n\n"
    "BINDING = enacted primary or subsidiary legislation: an Act, Ordinance, "
    "Enactment, Decree, Regulations, Rules, Order, By-laws, or a statute named "
    "'... Code' (e.g. Penal Code).\n"
    "NON_BINDING = any policy/advisory genre: a strategy, guideline, guidance, "
    "code of practice or conduct, framework, policy, circular, advisory, handbook, "
    "report, discussion/consultation paper, FAQ, or explanatory note — EVEN when "
    "published by a government body on a government domain.\n\n"
    "Judge the DOCUMENT ITSELF from its title and text, not the host. If genuinely "
    "unsure, answer 'unknown'. Output only the required schema."
)


def _llm_binding_prompt(title: str, url: str, text: str) -> str:
    excerpt = " ".join((text or "").split())[:2000]
    return (
        "Classify this single document.\n\n"
        f"TITLE: {title}\n"
        f"URL: {url}\n"
        f"TEXT_EXCERPT (first 2000 chars):\n{excerpt}\n\n"
        'Return JSON: {"label": "binding"|"non_binding"|"unknown", '
        '"reason": "<short reason>"}.'
    )


class LlmBindingClassifier:
    """LLM-backed BindingClassifierPort that fails safe onto a heuristic backstop.

    Guarantees (constraint C2):
      * A structural primary-law-URL match returns BINDING WITHOUT calling the
        model, so a model error can never drop a real statute reached on a law
        portal, and the model spends tokens only on the ambiguous middle.
      * A bad/empty/unparseable/invalid model response falls back to the HEURISTIC,
        never to an unconditional BINDING.
      * The model may only produce BINDING or GUIDANCE from an explicit label; an
        "unknown"/unrecognised label defers to the heuristic's deterministic answer.
    """

    def __init__(self, llm: object, *, heuristic: HeuristicBindingClassifier | None = None):
        self._llm = llm
        self._heuristic = heuristic or HeuristicBindingClassifier()

    def classify(self, *, title: str, url: str, text: str) -> BindingJudgement:
        base = self._heuristic.classify(title=title, url=url, text=text)
        # Structural certainty short-circuits the model: a primary-law instrument
        # URL is a hard fact about the portal, not a judgement call, and must never
        # be overturned by a model that could hallucinate a real statute into
        # "guidance". This is the anti-drop guarantee.
        if base.binding is Binding.BINDING and base.reason == "primary_law_url":
            return base

        from pydantic import BaseModel

        class _BindingLabel(BaseModel):
            label: str = "unknown"
            reason: str = ""

        try:
            payload, _usage = self._llm.structured_generate(  # type: ignore[attr-defined]
                system=_LLM_SYSTEM,
                prompt=_llm_binding_prompt(title, url, text),
                schema=_BindingLabel,
            )
        except Exception:
            # Any adapter error (network, rate limit, SDK, truncated JSON that the
            # adapter's parse_llm_json already turned into {}) -> deterministic
            # backstop. NEVER an unconditional BINDING.
            return base
        if not isinstance(payload, dict):
            return base
        label = str(payload.get("label", "")).strip().lower().replace("-", "_")
        reason = f"llm:{str(payload.get('reason', '')).strip()[:80]}"
        if label == "binding":
            return BindingJudgement(Binding.BINDING, reason=reason, confidence=0.8)
        if label in ("non_binding", "nonbinding", "guidance", "non_binding_guidance"):
            return BindingJudgement(Binding.GUIDANCE, reason=reason, confidence=0.8)
        # "unknown" or anything unrecognised -> defer to the deterministic heuristic.
        return base


__all__ = ["HeuristicBindingClassifier", "LlmBindingClassifier"]
