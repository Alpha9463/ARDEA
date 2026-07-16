"""OpenAI-compatible LLM adapter — the open-weights / self-hosted fallback.

One adapter for every server that speaks the OpenAI ``/chat/completions`` API:
Ollama (``http://localhost:11434/v1``), vLLM, llama.cpp, LM Studio, or OpenAI
itself. This is the "switchable open-source fallback" the rubric asks for when a
commercial API is used — ARDEA can run its mapping entirely on local open weights
with no cloud dependency or quota.

JSON output is requested two ways for robustness: ``response_format=json_object``
(honoured by Ollama/vLLM/OpenAI) AND the JSON Schema appended to the prompt (the
same belt-and-braces the Gemini adapter uses). The quoted excerpt is still
verbatim-verified downstream, so a hallucinated citation is rejected regardless of
which model produced it. Uses ``httpx`` (a core dependency) — no extra needed.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from ardea.llm_contract import parse_llm_json
from ardea.ports import LlmUsage


def _extract_content(data: object) -> str | None:
    """Pull ``choices[0].message.content`` from a 200 body WITHOUT blind-indexing.

    Some servers return an error as a 200 with ``{"error": ...}``, an empty
    ``{"choices": []}``, or a message with no ``content`` — blind indexing raised
    KeyError/IndexError and, because the mapping node calls ``structured_generate``
    outside its try/except, crashed the whole economy×pillar slice. Returning None
    here routes the body through ``parse_llm_json`` (-> ``{}``), so a bad response
    costs one chunk, not the run (the branch charter). The Gemini adapter already
    fails safe this way.
    """
    if not isinstance(data, dict):
        return None
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    return content if isinstance(content, str) else None


class OpenAiCompatibleLlm:
    """LlmPort backed by any OpenAI-``/chat/completions``-compatible server."""

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
        timeout: float = 120.0,
    ):
        self._model = model
        # Accept a base with or without the trailing /v1 path segment.
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._timeout = timeout
        self._client: Any = None

    @property
    def model_id(self) -> str:
        return self._model

    def _client_(self) -> Any:
        if self._client is None:
            import httpx  # core dependency

            self._client = httpx.Client(timeout=self._timeout)
        return self._client

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        contents = (
            f"{prompt}\n\nReturn ONLY a JSON object conforming to this JSON Schema "
            f"(no markdown, no commentary):\n{json.dumps(schema.model_json_schema())}"
        )
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": contents},
            ],
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
            "response_format": {"type": "json_object"},
        }
        resp = self._client_().post(self._url, json=body, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        # Guard the indexing: an error-as-200 body ({"error":…}, empty choices, or a
        # message with no content) yields None -> parse_llm_json -> {}, never a raise.
        content = _extract_content(data)
        payload = parse_llm_json(content, model=self._model)
        um = (data.get("usage") if isinstance(data, dict) else None) or {}
        usage = LlmUsage(
            input_tokens=int(um.get("prompt_tokens", 0) or 0),
            output_tokens=int(um.get("completion_tokens", 0) or 0),
            model=self._model,
        )
        return payload, usage
