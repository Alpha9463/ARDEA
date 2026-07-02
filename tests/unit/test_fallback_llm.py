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


# --- #56: narrowed container-default predicate + close() lifecycle ---


class _BoomWith:
    """Primary that raises a chosen exception type."""

    def __init__(self, exc: Exception):
        self._exc = exc

    @property
    def model_id(self) -> str:
        return "primary"

    def structured_generate(self, *, system: str, prompt: str, schema: object):  # type: ignore[no-untyped-def]
        raise self._exc


def test_default_predicate_falls_back_on_provider_errors() -> None:
    # Transport/status/quota errors and malformed provider payloads re-route.
    import httpx

    from ardea.adapters.llm import default_should_fallback

    for exc in (
        RuntimeError("quota exhausted"),
        httpx.ConnectError("refused"),
        KeyError("choices"),  # 200 with an error body -> payload-shape, not a code bug
        ValueError("bad json"),
    ):
        assert default_should_fallback(exc) is True


def test_default_predicate_surfaces_programming_errors() -> None:
    from ardea.adapters.llm import default_should_fallback

    for exc in (TypeError("bad args"), AttributeError("no attr"), NameError("undefined")):
        assert default_should_fallback(exc) is False


def test_programming_error_in_primary_is_not_masked_by_fallback() -> None:
    from ardea.adapters.llm import default_should_fallback

    fb = FallbackLlm(
        _BoomWith(TypeError("schema misuse")),
        _Ok("fallback", {"provisions": [2]}),
        should_fallback=default_should_fallback,
    )
    with pytest.raises(TypeError):
        _gen(fb)


def test_provider_error_still_falls_back_under_default_predicate() -> None:
    from ardea.adapters.llm import default_should_fallback

    fb = FallbackLlm(
        _BoomWith(KeyError("choices")),  # malformed provider payload
        _Ok("fallback", {"provisions": [2]}),
        should_fallback=default_should_fallback,
    )
    payload, usage = _gen(fb)
    assert payload == {"provisions": [2]}
    assert usage.model == "fallback"


def test_build_llm_passes_narrowed_predicate() -> None:
    from ardea.adapters.llm import default_should_fallback
    from ardea.config import load_models_config
    from ardea.container import _build_llm

    llm = _build_llm(_settings(llm="gemini", llm_fallback="ollama"), load_models_config())
    assert isinstance(llm, FallbackLlm)
    assert llm._should_fallback is default_should_fallback


class _Closeable(_Ok):
    def __init__(self, name: str):
        super().__init__(name, {"provisions": []})
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


def test_openai_compatible_close_releases_and_recreates_client() -> None:
    from ardea.adapters.llm.openai_compatible import OpenAiCompatibleLlm

    llm = OpenAiCompatibleLlm(model="m", base_url="http://localhost:11434/v1")
    llm.close()  # idempotent no-op before any client exists
    client = llm._client_()
    assert llm._client is client
    llm.close()
    assert llm._client is None
    assert client.is_closed  # the pool was genuinely released
    # Still usable: the next call lazily re-creates a fresh client.
    fresh = llm._client_()
    assert fresh is not client and not fresh.is_closed
    llm.close()


def test_fallback_close_propagates_to_both_backends() -> None:
    primary, fallback = _Closeable("primary"), _Closeable("fallback")
    FallbackLlm(primary, fallback).close()
    assert (primary.closed, fallback.closed) == (1, 1)


def test_caching_close_propagates_to_inner(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from ardea.adapters.llm import CachingLlm

    inner = _Closeable("inner")
    CachingLlm(inner, tmp_path).close()
    assert inner.closed == 1


def test_run_pipeline_closes_llm() -> None:
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import Pillar
    from ardea.pipeline import run_pipeline

    container = build_container(get_settings())

    class _SpyLlm:
        def __init__(self, inner):  # type: ignore[no-untyped-def]
            self._inner = inner
            self.closed = 0

        @property
        def model_id(self) -> str:
            return self._inner.model_id

        def structured_generate(self, **kw):  # type: ignore[no-untyped-def]
            return self._inner.structured_generate(**kw)

        def close(self) -> None:
            self.closed += 1

    spy = _SpyLlm(container.llm)
    container.llm = spy
    run_pipeline(container, "SG", Pillar.CROSS_BORDER)
    assert spy.closed == 1  # the cleanup path releases the LLM like the crawler


# --- gate follow-up: malformed 200 payloads normalise to ValueError (fallback-eligible) ---


class _FakeResp:
    def __init__(self, data: object):
        self._data = data

    def raise_for_status(self) -> None:  # 200 OK
        pass

    def json(self) -> object:
        return self._data


class _FakeHttpClient:
    def __init__(self, data: object):
        self._data = data

    def post(self, url: str, **kw: object) -> _FakeResp:  # type: ignore[no-untyped-def]
        return _FakeResp(self._data)


def _openai_llm_with_payload(data: object):  # type: ignore[no-untyped-def]
    from ardea.adapters.llm.openai_compatible import OpenAiCompatibleLlm

    llm = OpenAiCompatibleLlm(model="m", base_url="http://localhost:11434/v1")
    llm._client = _FakeHttpClient(data)  # inject: no network
    return llm


@pytest.mark.parametrize(
    "data",
    [
        {"choices": None},  # null choices -> TypeError if unguarded
        {"choices": [None]},  # null element -> TypeError if unguarded
        {"choices": [{"message": None}]},  # null message -> TypeError if unguarded
        {},  # missing choices -> KeyError if unguarded
        {"choices": [{"message": {"content": 42}}]},  # non-string content
    ],
)
def test_malformed_200_payload_raises_value_error(data: object) -> None:
    # The adapter normalises EVERY malformed-payload shape to ValueError so the
    # narrowed predicate treats it as provider misbehaviour (falls back), never as
    # a programming error (which would surface and skip the fallback).
    from ardea.adapters.llm import default_should_fallback

    llm = _openai_llm_with_payload(data)
    with pytest.raises(ValueError) as exc_info:
        llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)
    assert default_should_fallback(exc_info.value) is True  # fallback-eligible


def test_content_parts_list_is_joined_not_rejected() -> None:
    # Some OpenAI-compatible servers emit the content-parts form; join the text.
    data = {
        "choices": [
            {
                "message": {
                    "content": [
                        {"type": "text", "text": '{"provisions"'},
                        {"type": "text", "text": ": []}"},
                    ]
                }
            }
        ]
    }
    payload, _usage = _openai_llm_with_payload(data).structured_generate(
        system="s", prompt="p", schema=LlmMappingResponse
    )
    assert payload == {"provisions": []}


def test_malformed_primary_payload_reroutes_to_fallback() -> None:
    # End-to-end: a primary served a pathological 200 -> ValueError -> fallback serves.
    from ardea.adapters.llm import default_should_fallback

    primary = _openai_llm_with_payload({"choices": None})
    fb = FallbackLlm(
        primary, _Ok("fallback", {"provisions": [2]}), should_fallback=default_should_fallback
    )
    payload, usage = _gen(fb)
    assert payload == {"provisions": [2]}
    assert usage.model == "fallback"
