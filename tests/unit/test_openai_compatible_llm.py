"""OpenAI-compatible LLM adapter (the open-weights / self-hosted fallback).

Drives structured_generate against an injected fake HTTP client so no server is
needed: asserts it parses the chat-completion content as JSON, reads token usage,
and sends a well-formed request (system+user messages, JSON-object response mode,
schema in the prompt, optional bearer auth).
"""

from __future__ import annotations

from typing import Any

from ardea.adapters.llm.openai_compatible import OpenAiCompatibleLlm
from ardea.llm_contract import LlmMappingResponse


class _Resp:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, Any]:
        return self._data


class _Client:
    """Records the last POST and returns a canned OpenAI-style response."""

    def __init__(self, data: dict[str, Any]):
        self._data = data
        self.captured: dict[str, Any] = {}

    def post(self, url: str, json: dict[str, Any], headers: dict[str, str]) -> _Resp:
        self.captured = {"url": url, "json": json, "headers": headers}
        return _Resp(self._data)


_OK = {
    "choices": [{"message": {"content": '{"provisions": []}'}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 5},
}


def test_parses_content_and_usage_and_request_shape() -> None:
    llm = OpenAiCompatibleLlm(
        model="qwen2.5:7b-instruct", base_url="http://localhost:11434/v1", api_key="tok"
    )
    client = _Client(_OK)
    llm._client = client

    payload, usage = llm.structured_generate(
        system="sys", prompt="map this", schema=LlmMappingResponse
    )

    assert payload == {"provisions": []}
    assert usage.input_tokens == 12
    assert usage.output_tokens == 5
    assert usage.model == "qwen2.5:7b-instruct"
    # Request shape: OpenAI chat-completions endpoint, JSON-object mode, schema in prompt.
    assert client.captured["url"] == "http://localhost:11434/v1/chat/completions"
    body = client.captured["json"]
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert body["messages"][1]["role"] == "user"
    assert "JSON Schema" in body["messages"][1]["content"]
    assert client.captured["headers"]["Authorization"] == "Bearer tok"


def test_omits_auth_header_when_no_key() -> None:
    # Ollama needs no API key -> no Authorization header is sent.
    llm = OpenAiCompatibleLlm(model="qwen2.5:7b-instruct", base_url="http://localhost:11434/v1")
    client = _Client(_OK)
    llm._client = client
    llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)
    assert "Authorization" not in client.captured["headers"]


class _ConnRefusedClient:
    """Simulates no server listening — post() raises httpx.ConnectError."""

    def post(self, url: str, json: dict[str, Any], headers: dict[str, str]) -> _Resp:
        import httpx

        raise httpx.ConnectError("[Errno 61] Connection refused")


def test_connect_error_becomes_actionable_unreachable_error() -> None:
    import pytest

    from ardea.adapters.llm import LlmUnreachableError, default_should_fallback

    llm = OpenAiCompatibleLlm(model="qwen2.5:7b-instruct", base_url="http://localhost:11434/v1")
    llm._client = _ConnRefusedClient()

    with pytest.raises(LlmUnreachableError) as exc_info:
        llm.structured_generate(system="s", prompt="p", schema=LlmMappingResponse)

    err = exc_info.value
    assert err.base_url == "http://localhost:11434/v1"
    assert "ollama serve" in str(err)
    # Non-programming error -> a configured fallback still re-routes to it.
    assert default_should_fallback(err) is True
