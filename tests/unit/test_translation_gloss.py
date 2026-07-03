"""#51 — non-English snippets carry an English gloss in Notes.

The verbatim snippet must stay in the ORIGINAL script (the deterministic gate
rejects a translation), so the reviewer-facing English travels as an
"EN gloss: ..." note. Pins: the gloss lands in VerifiedMapping.notes, the
verbatim gate still runs against the original-script text, and an empty gloss
adds no note (English sources unchanged).
"""

from __future__ import annotations

from types import SimpleNamespace

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.models import Chunk, Document, DocumentType, Pillar
from ardea.llm_contract import MAPPING_SYSTEM, LlmProvision
from ardea.pipeline.nodes import RankedCandidate, _verify_and_route

_RU = (
    "Статья 18. При сборе персональных данных оператор обязан обеспечить запись, "
    "систематизацию, накопление и хранение персональных данных граждан Российской "
    "Федерации с использованием баз данных, находящихся на территории Российской "
    "Федерации."
)


def _fixture(text: str):
    container = build_container(get_settings())
    spec = container.registry.regulatory_for_pillar(Pillar.CROSS_BORDER)[0]
    doc = Document(
        id="d",
        country="RU",
        source_url="https://pravo.gov.ru/152-fz",
        doc_type=DocumentType.HTML,
        title="152-FZ",
        text=text,
    )
    chunk = Chunk(
        id="c",
        document_id="d",
        article_ref="Статья 18",
        text=text,
        char_start=0,
        char_end=len(text),
    )
    rc = RankedCandidate(spec=spec, semantic=0.0, keyword=1.0, final_rank=1.1)
    return container, doc, chunk, spec, rc


def test_gloss_lands_in_notes_and_verbatim_stays_original_script() -> None:
    container, doc, chunk, spec, rc = _fixture(_RU)
    prov = SimpleNamespace(
        verbatim_excerpt="с использованием баз данных, находящихся на территории Российской Федерации",
        mapping_rationale="data-residency requirement for RU citizens' data",
        translation_gloss="using databases located within the territory of the Russian Federation",
        conflict_detected=False,
        reasoning_trace="",
        confidence=0.9,
    )
    vm = _verify_and_route(
        container, doc, chunk, prov, spec, "RU", KnownProvisionIndex(), ranked=rc
    )
    assert vm.verbatim_ok  # the gate verified the ORIGINAL-script quote
    assert "баз данных" in vm.mapping.source_span.verbatim_excerpt  # never translated
    assert "EN gloss: using databases located within" in vm.notes


def test_empty_gloss_adds_no_note() -> None:
    text = "Section 26. An organisation shall not transfer personal data overseas."
    container, doc, chunk, spec, rc = _fixture(text)
    prov = SimpleNamespace(
        verbatim_excerpt="shall not transfer personal data overseas",
        mapping_rationale="transfer restriction",
        translation_gloss="",
        conflict_detected=False,
        reasoning_trace="",
        confidence=0.9,
    )
    vm = _verify_and_route(
        container, doc, chunk, prov, spec, "SG", KnownProvisionIndex(), ranked=rc
    )
    assert "EN gloss" not in vm.notes


def test_contract_declares_the_gloss_and_prompt_teaches_it() -> None:
    assert LlmProvision(indicator_code="P6-I1", verbatim_excerpt="x").translation_gloss == ""
    assert "translation_gloss" in MAPPING_SYSTEM
    assert "ORIGINAL language" in MAPPING_SYSTEM


def test_overlong_generated_prose_is_clipped_not_fatal() -> None:
    # A live model occasionally overruns the 300-char cap on rationale/gloss; the
    # contract clips generated prose instead of failing the slice. Verbatim text
    # is never clipped.
    long = "x" * 400
    prov = LlmProvision(
        indicator_code="P6-I1",
        verbatim_excerpt=long,
        mapping_rationale=long,
        translation_gloss=long,
    )
    assert len(prov.mapping_rationale) == 300 and prov.mapping_rationale.endswith("...")
    assert len(prov.translation_gloss) == 300
    assert prov.verbatim_excerpt == long  # source quotes are sacred
