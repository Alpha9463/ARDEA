"""#43 — one chunk's provider failure must not kill the whole economy run.

A live mapper can fail on a single chunk (truncation that survived retries, a
transient 5xx, malformed payload with no fallback). map_documents degrades that
chunk to "yields nothing" and keeps going; only when EVERY chunk fails (provider
effectively dead) does the error surface — and an unreachable self-hosted
endpoint still aborts loudly so the CLI can print the fix.
"""

from __future__ import annotations

import pytest

from ardea.adapters.llm import LlmUnreachableError
from ardea.config import get_settings
from ardea.container import build_container
from ardea.domain.discovery import KnownProvisionIndex
from ardea.domain.models import Document, DocumentType, Pillar
from ardea.pipeline.nodes import map_documents
from ardea.ports import LlmUsage

_TEXT = (
    "Section 26. An organisation must not transfer personal data outside Singapore.\n"
    "Section 27. An organisation may transfer personal data with consent to the transfer."
)


def _doc() -> Document:
    return Document(
        id="d1",
        country="SG",
        source_url="https://sso.agc.gov.sg/Act/PDPA2012",
        doc_type=DocumentType.HTML,
        title="PDPA",
        text=_TEXT,
    )


class _FlakyLlm:
    """Fails on the first chunk call, succeeds (empty) afterwards."""

    model_id = "flaky-test"

    def __init__(self, fail_first: int, error: Exception):
        self.calls = 0
        self.fail_first = fail_first
        self.error = error

    def structured_generate(self, *, system: str, prompt: str, schema):  # noqa: ANN001
        self.calls += 1
        if self.calls <= self.fail_first:
            raise self.error
        return {"provisions": []}, LlmUsage(input_tokens=1, output_tokens=1, model=self.model_id)


def _container_with(llm) -> object:  # noqa: ANN001
    from dataclasses import replace

    return replace(build_container(get_settings()), llm=llm)


def test_one_failing_chunk_degrades_instead_of_killing_the_run() -> None:
    llm = _FlakyLlm(fail_first=1, error=ValueError("truncated even after escalation"))
    verified, usage = map_documents(
        _container_with(llm), "SG", Pillar.CROSS_BORDER, [_doc()], KnownProvisionIndex()
    )
    assert llm.calls >= 2  # the run continued past the failure
    assert verified == []  # no mappings from the empty/failed chunks — but no crash


def test_all_chunks_failing_surfaces_the_provider_error() -> None:
    llm = _FlakyLlm(fail_first=10_000, error=ValueError("provider dead"))
    with pytest.raises(ValueError, match="provider dead"):
        map_documents(
            _container_with(llm), "SG", Pillar.CROSS_BORDER, [_doc()], KnownProvisionIndex()
        )


def test_unreachable_endpoint_still_aborts_loudly() -> None:
    llm = _FlakyLlm(
        fail_first=10_000, error=LlmUnreachableError("http://localhost:11434/v1", "qwen")
    )
    with pytest.raises(LlmUnreachableError):
        map_documents(
            _container_with(llm), "SG", Pillar.CROSS_BORDER, [_doc()], KnownProvisionIndex()
        )
