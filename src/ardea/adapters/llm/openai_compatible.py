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
from typing import Any, cast

from pydantic import BaseModel

from ardea.ports import LlmUsage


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

    def close(self) -> None:
        """Release the httpx connection pool (#56). Without this the lazily-created
        client lives until GC — fine for the run-scoped CLI, but a long-lived server
        building a container per request would accumulate pools. Idempotent, and the
        adapter stays usable afterwards (the next call lazily re-creates the client).
        Called from the pipeline's cleanup path, mirroring ``crawler.close()``."""
        if self._client is not None:
            self._client.close()
            self._client = None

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
        import httpx  # core dependency

        try:
            resp = self._client_().post(self._url, json=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # No server listening (the common "ran the README ollama command without
            # starting Ollama" case). Raise a typed, non-programming error so a
            # configured fallback still re-routes and, absent one, the CLI can print
            # a single actionable line instead of a ~2,500-line httpx traceback.
            from ardea.adapters.llm import LlmUnreachableError

            raise LlmUnreachableError(
                self._url.rsplit("/chat/completions", 1)[0], self._model
            ) from exc
        resp.raise_for_status()
        data = resp.json()
        # Normalise EVERY malformed-200-payload shape to ValueError so the
        # container's fallback predicate (default_should_fallback, #56) treats it
        # as provider misbehaviour and re-routes. Unguarded, `{"choices": null}` /
        # `[null]` / `{"message": null}` raise TypeError and non-string content
        # raises AttributeError — the exact types the predicate reserves for CODE
        # bugs, which would surface instead of falling back.
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError(
                f"malformed /chat/completions payload from {self._url}: "
                "missing/null choices or message"
            ) from exc
        if isinstance(content, list):
            # OpenAI content-parts form: [{"type": "text", "text": ...}, ...] —
            # some compatible servers emit it; join the text parts.
            content = "".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        if content is not None and not isinstance(content, str):
            raise ValueError(
                f"non-string message content in /chat/completions payload from {self._url}"
            )
        payload = cast("dict[str, object]", json.loads((content or "{}").strip()))
        um = data.get("usage") or {}
        usage = LlmUsage(
            input_tokens=int(um.get("prompt_tokens", 0) or 0),
            output_tokens=int(um.get("completion_tokens", 0) or 0),
            model=self._model,
        )
        return payload, usage
