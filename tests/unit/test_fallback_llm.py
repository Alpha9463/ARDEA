"""FallbackLlm resilience + container wiring of the open-weights fallback.

A commercial primary (e.g. Gemini) wrapped with a self-hosted open-weights
fallback (e.g. Ollama) must transparently re-route on a primary error so live
AI-mode never hangs/crashes on a provider quota/outage — while keeping a stable
cache identity and honest per-call provenance.
"""

from __future__ import annotations

import pytest

from ardea.adapters.llm import FallbackLlm
from ardea.llm_contract import LlmMappingResponse
from ardea.ports import LlmUsage


class _Ok:
    def __init__(self, name: str, payload: dict[str, object]):
        self._name = name
        self._payload = payload

    @property
    def model_id(self) -> str:
        return self._name

    def structured_generate(self, *, system: str, prompt: str, schema: object):  # type: ignore[no-untyped-def]
        return self._payload, LlmUsage(model=self._name)


class _Boom:
    def __init__(self, name: str):
        self._name = name

    @property
    def model_id(self) -> str:
        return self._name

    def structured_generate(self, *, system: str, prompt: str, schema: object):  # type: ignore[no-untyped-def]
        raise RuntimeError("quota exhausted")


def _gen(llm: FallbackLlm):  # type: ignore[no-untyped-def]
    return llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)


def test_uses_primary_when_it_succeeds() -> None:
    fb = FallbackLlm(_Ok("primary", {"provisions": [1]}), _Ok("fallback", {"provisions": [2]}))
    payload, usage = _gen(fb)
    assert payload == {"provisions": [1]}
    assert usage.model == "primary"
    assert fb.model_id == "primary"  # stable cache identity = primary


def test_routes_to_fallback_on_primary_error() -> None:
    fb = FallbackLlm(_Boom("primary"), _Ok("fallback", {"provisions": [2]}))
    payload, usage = _gen(fb)
    assert payload == {"provisions": [2]}
    assert usage.model == "fallback"  # provenance reflects who actually served


def test_propagates_when_both_fail() -> None:
    fb = FallbackLlm(_Boom("primary"), _Boom("fallback"))
    with pytest.raises(RuntimeError):
        _gen(fb)


def test_respects_should_fallback_predicate() -> None:
    # A predicate can scope fallback to specific errors; here it declines, so the
    # primary's error propagates instead of masking it.
    fb = FallbackLlm(_Boom("primary"), _Ok("fallback", {}), should_fallback=lambda _e: False)
    with pytest.raises(RuntimeError):
        _gen(fb)


def _settings(**kw: object):  # type: ignore[no-untyped-def]
    # conftest forces ARDEA_LLM=stub in the env (hermetic offline default), which
    # outranks an init kwarg; model_copy(update=...) overrides the fields directly.
    from ardea.config.settings import Settings

    return Settings(_env_file=None).model_copy(update=kw)


def test_build_llm_wires_ollama_adapter() -> None:
    from ardea.adapters.llm.openai_compatible import OpenAiCompatibleLlm
    from ardea.config import load_models_config
    from ardea.container import _build_llm

    llm = _build_llm(_settings(llm="ollama"), load_models_config())
    assert isinstance(llm, OpenAiCompatibleLlm)
    assert llm.model_id == "qwen2.5:7b-instruct"


def test_build_llm_wraps_primary_with_fallback() -> None:
    from ardea.config import load_models_config
    from ardea.container import _build_llm

    llm = _build_llm(_settings(llm="gemini", llm_fallback="ollama"), load_models_config())
    assert isinstance(llm, FallbackLlm)
    assert llm.model_id == "gemini-2.5-flash"  # primary identity preserved


def test_build_llm_no_fallback_when_unset() -> None:
    from ardea.config import load_models_config
    from ardea.container import _build_llm

    llm = _build_llm(_settings(llm="gemini"), load_models_config())
    assert not isinstance(llm, FallbackLlm)
