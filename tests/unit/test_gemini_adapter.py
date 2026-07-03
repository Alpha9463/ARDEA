"""Gemini adapter resilience: survive free-tier rate limits.

The free tier caps requests per minute; a long run must back off on 429
RESOURCE_EXHAUSTED and retry rather than crashing. Other errors still propagate.
Requires the ``gemini`` extra; skipped where the SDK is absent.
"""

from __future__ import annotations

import time
from typing import Any, ClassVar

import pytest

pytest.importorskip("google.genai")

from google.genai import errors as genai_errors  # noqa: E402

from ardea.adapters.llm.gemini import GeminiLlm  # noqa: E402
from ardea.llm_contract import LlmMappingResponse  # noqa: E402


def _client_index_error_then_ok(fail_times: int, code: int) -> tuple[Any, dict[str, int]]:
    calls = {"n": 0}

    class _Resp:
        text = '{"provisions": []}'
        usage_metadata = None

    class _Models:
        def generate_content(self, **_kw: object) -> _Resp:
            calls["n"] += 1
            if calls["n"] <= fail_times:
                raise genai_errors.ClientError(
                    code,
                    {"error": {"code": code, "status": "RESOURCE_EXHAUSTED", "message": "quota"}},
                )
            return _Resp()

    class _Client:
        models = _Models()

    return _Client(), calls


def test_gemini_backs_off_and_retries_on_429(monkeypatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)  # don't actually wait
    llm = GeminiLlm(model="gemini-2.5-flash", api_key="x")
    client, calls = _client_index_error_then_ok(fail_times=2, code=429)
    llm._client = client

    raw, _usage = llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)
    assert calls["n"] == 3  # two 429s, then success
    assert raw == {"provisions": []}


def test_gemini_reraises_non_rate_limit_errors(monkeypatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    llm = GeminiLlm(model="gemini-2.5-flash", api_key="x")
    client, _calls = _client_index_error_then_ok(fail_times=1, code=400)
    llm._client = client

    with pytest.raises(genai_errors.ClientError):
        llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)


def _client_returning(text: str, finish: str | None) -> Any:
    """A fake client whose single candidate carries ``text`` + a finish reason."""

    class _Reason:
        name = finish

    class _Cand:
        finish_reason = _Reason() if finish is not None else None

    class _Resp:
        candidates: ClassVar = [_Cand()]
        usage_metadata = None

    _Resp.text = text  # type: ignore[attr-defined]

    class _Models:
        def generate_content(self, **_kw: object) -> Any:
            return _Resp()

    class _Client:
        models = _Models()

    return _Client()


def test_gemini_truncated_json_normalised_to_valueerror() -> None:
    """A response cut off at max_output_tokens (2.5-flash thinking budget) leaves
    unterminated JSON. That is provider misbehaviour, not a code bug: the adapter
    must raise a clean, diagnosable ValueError (fallback-eligible) — never let a
    raw JSONDecodeError crash the run."""
    llm = GeminiLlm(model="gemini-2.5-flash", api_key="x")
    llm._client = _client_returning(
        '{"provisions": [{"indicator_code": "P7-I1", "verbat', "MAX_TOKENS"
    )

    with pytest.raises(ValueError, match="truncated at max_output_tokens"):
        llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)


def test_gemini_valid_json_still_parses() -> None:
    """The happy path (STOP finish reason, complete JSON) is unaffected."""
    llm = GeminiLlm(model="gemini-2.5-flash", api_key="x")
    llm._client = _client_returning('{"provisions": []}', "STOP")

    raw, _usage = llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)
    assert raw == {"provisions": []}


def _client_truncated_then_ok() -> Any:
    """First call returns MAX_TOKENS-truncated JSON; second (escalated) completes."""

    class _Models:
        calls: ClassVar[list[int]] = []

        def generate_content(self, **kw: object) -> Any:
            cfg = kw.get("config")
            _Models.calls.append(getattr(cfg, "max_output_tokens", 0))
            truncated = len(_Models.calls) == 1
            text = (
                '{"provisions": [{"indicator_code": "P7-I1", "verbat'
                if truncated
                else '{"provisions": []}'
            )
            finish = "MAX_TOKENS" if truncated else "STOP"

            class _Reason:
                name = finish

            class _Cand:
                finish_reason = _Reason()

            class _Resp:
                candidates: ClassVar = [_Cand()]
                usage_metadata = None

            _Resp.text = text  # type: ignore[attr-defined]
            return _Resp()

    class _Client:
        models = _Models()

    return _Client()


def test_gemini_escalates_the_ceiling_once_on_truncation() -> None:
    """A MAX_TOKENS-truncated response retries ONCE with a doubled ceiling (a live
    dress-rehearsal failure mode, #43) — and the escalated attempt's JSON parses."""
    llm = GeminiLlm(model="gemini-2.5-flash", api_key="x", max_tokens=1000)
    client = _client_truncated_then_ok()
    llm._client = client
    payload, _usage = llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)
    assert payload == {"provisions": []}
    assert client.models.calls == [1000, 2000]  # base ceiling, then doubled
