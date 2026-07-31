"""Raw-provision (paste-a-clause) mode must always consult the mapper.

A pasted clause can miss every indicator's phrase keywords AND the offline
hash-embedder threshold at once; Pass-1 then admitted nothing, the LLM was
never called, and the run returned 0 rows in ~0s on every engine (the
2026-08-01 TH PDPA s.28 dress-rehearsal failure). In raw-provision mode the
user has already asserted the text is relevant, so an empty Pass-1 now admits
every indicator unranked — the discovery path keeps the prefilter untouched.
"""

from __future__ import annotations

from dataclasses import replace

from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.models import Document, DocumentType, Pillar
from ardea.pipeline.nodes import map_documents
from ardea.pipeline.runner import run_pipeline_text
from ardea.ports import LlmUsage

# Thailand PDPA s.28 (translation): plainly a Pillar-6 conditional-transfer
# clause, yet it contains none of the P6 keyword phrases verbatim.
_TH_CLAUSE = (
    "In the case where the Personal Data Controller sends or transfers the "
    "Personal Data to a foreign country, the destination country or international "
    "organization that receives such Personal Data shall have adequate data "
    "protection standard, and shall be carried out in accordance with the rules "
    "for the protection of Personal Data as prescribed by the Committee."
)

# Off-topic text that legitimately matches no P6 indicator.
_WATER_FUND = "The State Water Supply Fund shall be administered by the Board."


class _CountingLlm:
    """Records whether the mapper was consulted; maps nothing."""

    model_id = "counting-test"

    def __init__(self) -> None:
        self.calls = 0

    def structured_generate(self, *, system: str, prompt: str, schema):
        self.calls += 1
        return {"provisions": []}, LlmUsage(input_tokens=1, output_tokens=1, model=self.model_id)


def _doc(text: str) -> Document:
    return Document(
        id="d1",
        country="TH",
        source_url="https://example.org/statute",
        doc_type=DocumentType.HTML,
        title="Statute",
        text=text,
    )


def test_pasted_clause_reaches_the_mapper_even_when_pass1_admits_nothing() -> None:
    llm = _CountingLlm()
    container = replace(build_container(get_settings()), llm=llm)
    result = run_pipeline_text(container, "TH", Pillar.CROSS_BORDER, _TH_CLAUSE)
    assert llm.calls >= 1  # the regression: this was 0 — mapper never consulted
    assert result.cost.input_tokens >= 1


def test_pasted_clause_with_keyword_phrase_maps_to_a_row_offline() -> None:
    # Full offline path: keyword admission -> stub mapper -> verbatim gate -> row.
    container = build_container(get_settings())
    clause = (
        "A data fiduciary shall not transfer personal data outside the territory "
        "unless the recipient jurisdiction ensures adequate protection and the "
        "data principal consents to the transfer."
    )
    result = run_pipeline_text(container, "TH", Pillar.CROSS_BORDER, clause)
    assert len(result.rows) >= 1
    assert all(row.verbatim_snippet in clause for row in result.rows)


def test_discovery_path_prefilter_is_unchanged() -> None:
    llm = _CountingLlm()
    container = replace(build_container(get_settings()), llm=llm)
    verified, usage = map_documents(
        container, "TH", Pillar.CROSS_BORDER, [_doc(_WATER_FUND)], KnownProvisionIndex()
    )
    assert llm.calls == 0  # default admit_all=False: unadmitted chunks stay skipped
    assert verified == []
    assert usage.input_tokens == 0
