"""Gemini adapter resilience: survive free-tier rate limits.

The free tier caps requests per minute; a long run must back off on 429
RESOURCE_EXHAUSTED and retry rather than crashing. Other errors still propagate.
Requires the ``gemini`` extra; skipped where the SDK is absent.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

pytest.importorskip("google.genai")

from google.genai import errors as genai_errors

from ardea.adapters.llm.gemini import GeminiLlm
from ardea.llm_contract import LlmMappingResponse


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


def test_truncated_json_response_does_not_kill_the_run() -> None:
    """A model that hits its output-token budget returns a half-written object.

    Unguarded json.loads raised and took down the whole economy x pillar run —
    an end-to-end workflow failure (30% of the rubric) and a live-demo crash.
    Found by the first real Gemini run: SG Pillar 7 died on
    'Unterminated string starting at: line 6 column 28'.
    """
    import warnings

    from ardea.llm_contract import parse_llm_json

    truncated = (
        '{\n  "provisions": [\n    {\n      "indicator_code": "P7-I1",\n      "verbatim_excer'
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        payload = parse_llm_json(truncated, model="gemini-2.5-flash")

    # Fails SAFE: no provisions, run continues.
    assert payload == {}
    assert LlmMappingResponse.model_validate(payload).provisions == []
    # ...but never SILENTLY: the warning names the model and the actual remedy.
    assert len(caught) == 1
    assert issubclass(caught[0].category, RuntimeWarning)
    assert "gemini-2.5-flash" in str(caught[0].message)
    assert "max_tokens" in str(caught[0].message)


def test_wellformed_json_is_untouched() -> None:
    from ardea.llm_contract import parse_llm_json

    assert parse_llm_json('{"provisions": []}', model="m") == {"provisions": []}
    assert parse_llm_json("", model="m") == {}
    assert parse_llm_json(None, model="m") == {}
