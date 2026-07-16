"""L1 discovery agent — autonomous navigation + reference-chasing.

A bounded frontier search that, starting from the per-country authority seeds
(and optional SearXNG results), navigates government portals to the actual legal
instruments and follows in-text cross-references to amending/subsidiary law. This
is the NEW-evidence engine: the reference-chaser is what surfaces provisions
beyond the documents a human would land on first.

Design notes:
* Every URL passes the AuthorityGate before fetch; non-government hosts are
  quarantined (logged, not fetched).
* It is deterministic and LLM-free by default (link/keyword heuristics), so it
  runs and is tested fully offline. Live runs swap in SearXNG + Playwright via
  config; an LLM-guided query/link planner can layer on later (same contract).
* Bounded by pages, depth, and documents so a live crawl stays finite and cheap.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urljoin, urlparse

from ardea.container import Container
from ardea.domain.countries import display_name
from ardea.domain.models import (
    AuthorityStatus,
    Binding,
    DiscoveredSource,
    Document,
    Pillar,
)
from ardea.domain.references import extract_references, normalize_reference
from ardea.ports import AuthorityVerdict, RawContent

# Word-boundary hints that mark a link as legislative (avoids "Contact", "FAQ"…).
_LAW_WORD_RE = re.compile(
    r"\b(acts?|regulations?|order|rules|legislation|statute|decree|notification|"
    r"gazette|subsidiary|ordinance|bill|by-?laws?)\b",
    re.I,
)
# URL path fragments common to legislation portals (SSO, FRL, AGC…).
_LAW_PATH_HINTS = ("/act/", "/sl/", "/ld/", "/acts/", "/legislation/", "/details/")
_SKIP_SCHEMES = ("mailto:", "javascript:", "tel:")

# legislation.gov.au registration IDs, e.g. /C2004A03712/latest .
_FRL_LANDING_RE = re.compile(r"^(/[A-Z]\d{4}[A-Z]\d+/latest)/?$")


def text_endpoints(url: str) -> list[str]:
    """Full-text endpoints for portals whose landing page is a JS shell.

    legislation.gov.au serves the rendered Act text at ``<landing>/text``, not on
    the SPA landing page, so a live crawl that only sees the landing HTML gets
    portal chrome. Surfacing the ``/text`` URL lets discovery reach the actual
    provisions. Offline this resolves to a URL with no fixture (skipped cleanly),
    so the fixtures are unaffected.
    """
    parsed = urlparse(url)
    if parsed.netloc.endswith("legislation.gov.au"):
        match = _FRL_LANDING_RE.match(parsed.path)
        if match:
            return [f"{parsed.scheme}://{parsed.netloc}{match.group(1)}/text"]
    # Singapore Statutes Online: the Act page's provisions are JS/structured HTML
    # that boilerplate-removal drops, but ?ViewType=Pdf is the official, clean,
    # section-numbered PDF — fetch that instead.
    if (
        parsed.netloc.endswith("sso.agc.gov.sg")
        and parsed.path.startswith(("/Act/", "/SL/"))
        and not parsed.path.lower().endswith(".pdf")  # a .pdf seed is already the PDF
        and "viewtype" not in parsed.query.lower()
    ):
        return [f"{parsed.scheme}://{parsed.netloc}{parsed.path}?ViewType=Pdf"]
    return []


@dataclass
class DiscoveryResult:
    """Output of the agent: mappable documents + every source seen (for the log)."""

    documents: list[Document] = field(default_factory=list)
    sources: list[DiscoveredSource] = field(default_factory=list)


def extract_links(raw_text: str | None, base_url: str) -> list[tuple[str, str]]:
    """Return ``(absolute_url, anchor_text)`` pairs from an HTML page.

    Uses BeautifulSoup when available (extra: extract), else a regex fallback so
    the offline path needs no dependency. Fragments and non-HTTP schemes dropped.
    """
    if not raw_text:
        return []
    pairs: list[tuple[str, str]] = []
    try:
        from bs4 import BeautifulSoup  # lazy (extra: extract)

        soup = BeautifulSoup(raw_text, "html.parser")
        anchors = [(a.get("href", ""), a.get_text(" ", strip=True)) for a in soup.find_all("a")]
    except ImportError:
        anchors = [
            (m.group(1), re.sub(r"<[^>]+>", " ", m.group(2)))
            for m in re.finditer(
                r"""<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", raw_text, re.I | re.S
            )
        ]
    for href, anchor in anchors:
        href = href.strip()
        if not href or href.startswith("#") or href.lower().startswith(_SKIP_SCHEMES):
            continue
        absolute, _ = urldefrag(urljoin(base_url, href))
        if not absolute.lower().startswith(("http://", "https://")):
            continue
        pairs.append((absolute, re.sub(r"\s+", " ", anchor).strip()))
    return pairs


class DiscoveryAgent:
    """Bounded frontier crawler over the container's ports."""

    def __init__(self, container: Container):
        self.c = container
        s = container.settings
        self.max_pages = s.discovery_max_pages
        self.max_depth = s.discovery_max_depth
        self.max_documents = s.discovery_max_documents

    def run(self, country: str, pillar: Pillar) -> DiscoveryResult:
        keywords = self._pillar_keywords(pillar)
        result = DiscoveryResult()
        visited: set[str] = set()
        enqueued: set[str] = set()
        frontier: deque[tuple[str, int, str]] = deque()

        def enqueue(url: str, depth: int, via: str) -> None:
            url, _ = urldefrag(url)
            if url in visited or url in enqueued or depth > self.max_depth:
                return
            enqueued.add(url)
            frontier.append((url, depth, via))
            # Also reach the portal's full-text endpoint (e.g. legislation.gov.au
            # serves the Act text at <landing>/text, not on the SPA landing page).
            for variant in text_endpoints(url):
                if variant not in visited and variant not in enqueued:
                    enqueued.add(variant)
                    frontier.append((variant, depth, via))

        for seed in self.c.search.seeds(country):
            enqueue(seed.url, 0, seed.discovered_via)
        for query in self._queries(country, pillar):
            for url in self.c.search.search(query, country, limit=5):
                enqueue(url, 0, "searxng")

        pages = 0
        while frontier and pages < self.max_pages and len(result.documents) < self.max_documents:
            url, depth, via = frontier.popleft()
            if url in visited:
                continue
            visited.add(url)

            verdict = self.c.authority.judge(url, country)
            source = DiscoveredSource(
                url=url,
                domain=urlparse(url).netloc.lower(),
                country=country.upper(),
                authority_status=verdict.status,
                binding=verdict.binding,
                kind=verdict.kind,
                discovered_via=via,
                quarantine_reason=None
                if verdict.status is AuthorityStatus.AUTHORITATIVE
                else verdict.reason,
            )
            result.sources.append(source)
            # Stream each gated source the moment it is judged, so a live crawl can
            # show what it is finding in real time (the SSE run endpoint relays this).
            self.c.trace.event("discovery.source", **source.model_dump(mode="json"))
            if verdict.status is not AuthorityStatus.AUTHORITATIVE:
                self.c.trace.event("discovery.quarantined", url=url, reason=verdict.reason)
                continue

            try:
                raw = self.c.crawler.fetch(url)
            except Exception as exc:  # dead link / missing fixture — skip, keep going
                source.quarantine_reason = f"fetch_failed:{type(exc).__name__}"
                self.c.trace.event("discovery.fetch_failed", url=url, error=str(exc))
                continue

            # How the bytes were obtained + the 'good citizen' signals, so the demo
            # can show robots compliance, the politeness delay applied, the fetch
            # method (HTTP vs browser), and cache hits.
            self.c.trace.event(
                "discovery.fetch",
                url=url,
                served_via=raw.served_via,
                robots_allowed=raw.robots_allowed,
                crawl_delay_s=raw.crawl_delay_s,
                throttle_wait_s=raw.throttle_wait_s,
            )
            pages += 1
            try:
                document = self.c.extractor.extract(raw, country)
                document.binding = verdict.binding
                document.discovered_via = via
                document.served_via = raw.served_via
                chunks = self.c.extractor.chunk(document)
            except Exception as exc:  # unparseable doc (e.g. a scan but no OCR backend) — skip
                source.quarantine_reason = f"extract_failed:{type(exc).__name__}"
                self.c.trace.event("discovery.extract_failed", url=url, error=str(exc))
                continue
            is_legal = any(ch.article_ref != "(document)" for ch in chunks)
            relevant = self._is_relevant(document.text, keywords)

            # DOCUMENT-LEVEL binding refinement. The authority gate judged the HOST
            # (domain-level): any URL on a known government law domain returns
            # BINDING. That leaks — a strategy paper / guideline / code of practice
            # published on such a domain is authoritative CONTEXT but NOT primary
            # law, and on the live run 78/79 AU-P7 rows cited a cyber-security
            # STRATEGY as the law. So re-judge the fetched DOCUMENT (title+text) and,
            # per the precision-over-recall pitch, only ever LOWER authority: a false
            # BINDING cites a strategy paper as law (the leak); keeping the gate's
            # verdict when the classifier is unsure never drops a real statute.
            document.binding = self._refine_binding(document, verdict, source, url)

            if is_legal and relevant and document.binding is Binding.BINDING:
                result.documents.append(document)
                self.c.trace.event(
                    "discovery.document",
                    source_url=document.source_url,
                    title=document.title,
                    binding=document.binding.value,
                    doc_type=document.doc_type.value,
                    ocr_cer=document.ocr_cer,
                    page_count=document.page_count,
                    text=document.text,
                    sections=len(chunks),
                    via=via,
                    served_via=document.served_via,
                )

            if depth < self.max_depth:
                self._expand(raw, document.text, depth, keywords, visited, enqueue, is_legal)

        return result

    # -- document-level binding refinement -----------------------------------
    def _refine_binding(
        self,
        document: Document,
        verdict: AuthorityVerdict,
        source: DiscoveredSource,
        url: str,
    ) -> Binding:
        """Refine the gate's domain-level binding tag to the document level.

        Only a domain-BINDING document can be a *false* primary-law citation, so
        that is the only case we re-judge; a GUIDANCE/UNKNOWN verdict is already
        non-citable and is returned untouched. The classifier may only turn BINDING
        into GUIDANCE (never the reverse): raising authority would let a doc-level
        guess promote a source the gate flagged non-binding, which is exactly the
        precision failure the pitch forbids. UNKNOWN/BINDING from the classifier
        keeps the gate's BINDING, so an unrecognised-but-real statute is never
        dropped. The source record is updated in lockstep so the discovery log is
        honest about the demotion.
        """
        if verdict.binding is not Binding.BINDING:
            return verdict.binding
        judgement = self.c.binding_classifier.classify(
            title=document.title, url=document.source_url, text=document.text
        )
        if judgement.binding is Binding.GUIDANCE:
            source.binding = Binding.GUIDANCE
            self.c.trace.event(
                "discovery.binding_refined",
                url=url,
                title=document.title,
                refined_to=Binding.GUIDANCE.value,
                reason=judgement.reason,
            )
            return Binding.GUIDANCE
        return Binding.BINDING

    # -- frontier expansion --------------------------------------------------
    def _expand(
        self,
        raw: RawContent,
        text: str,
        depth: int,
        keywords: set[str],
        visited: set[str],
        enqueue: Callable[[str, int, str], None],
        source_is_legal: bool,
    ) -> None:
        # A citation chase only makes sense FROM a legal instrument's own text. On
        # a portal/index page the extracted "references" are just the nav links'
        # own anchor labels, so a link followed there is a crawl, not a chase.
        references = (
            [normalize_reference(r) for r in extract_references(text)] if source_is_legal else []
        )
        for link_url, anchor in extract_links(raw.text, raw.url):
            if link_url in visited:
                continue
            if source_is_legal and self._matches_reference(anchor, references):
                enqueue(link_url, depth + 1, "reference_chase")
            elif self._is_law_link(anchor, link_url, keywords):
                enqueue(link_url, depth + 1, "crawl")

    @staticmethod
    def _matches_reference(anchor: str, references: list[str]) -> bool:
        a = normalize_reference(anchor)
        if len(a) < 6:
            return False
        return any(ref in a or a in ref for ref in references)

    @staticmethod
    def _is_law_link(anchor: str, url: str, keywords: set[str]) -> bool:
        path = urlparse(url).path.lower()
        if any(hint in path for hint in _LAW_PATH_HINTS):
            return True
        hay = f"{anchor} {path}".lower()
        if _LAW_WORD_RE.search(hay):
            return True
        return any(kw in hay for kw in keywords if " " in kw)

    # -- relevance + queries -------------------------------------------------
    def _pillar_keywords(self, pillar: Pillar) -> set[str]:
        kws: set[str] = set()
        for spec in self.c.registry.for_pillar(pillar):
            kws.update(k.lower() for k in spec.keywords)
        return kws

    @staticmethod
    def _is_relevant(text: str, keywords: set[str]) -> bool:
        # Collapse whitespace before matching: OCR'd scans wrap a provision across
        # lines, so a multi-word keyword ("must be processed in") would otherwise
        # be split by a newline and missed even though the text plainly contains it.
        low = re.sub(r"\s+", " ", text.lower())
        return any(kw in low for kw in keywords)

    def _queries(self, country: str, pillar: Pillar) -> list[str]:
        name = display_name(country)
        topic = (
            "cross-border personal data transfer"
            if pillar is Pillar.CROSS_BORDER
            else ("data protection and cybersecurity law")
        )
        queries = [f"{name} {topic}", f"{name} personal data protection act"]
        # One targeted query per regulatory indicator name for breadth.
        for spec in self.c.registry.regulatory_for_pillar(pillar):
            queries.append(f"{name} {spec.name}")
        return queries
