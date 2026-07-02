"""Google Gemini LLM adapter.

Uses the google-genai SDK with schema-constrained JSON output
(``response_mime_type=application/json`` + ``response_schema``), so the model
returns schema-valid indicator mappings. The quoted verbatim excerpt is still
re-verified deterministically downstream, so a hallucinated citation is rejected
regardless of the provider. Lazy import (extra: ``gemini``).
"""

from __future__ import annotations

import json
from typing import Any, cast

from pydantic import BaseModel

from ardea.ports import LlmUsage


def _finish_reason(resp: Any) -> str:
    """Best-effort finish reason of the first candidate (e.g. 'STOP', 'MAX_TOKENS').

    The SDK exposes it as an enum whose ``.name`` is the stable string; fall back to
    ``str`` for older shapes. Empty string when unavailable."""
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        return ""
    reason = getattr(candidates[0], "finish_reason", None)
    if reason is None:
        return ""
    return getattr(reason, "name", None) or str(reason)


class GeminiLlm:
    """LlmPort backed by Google Gemini (e.g. gemini-2.5-flash / -pro)."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None = None,
        max_tokens: int = 8192,
        temperature: float = 0.0,
    ):
        self._model = model
        self._api_key = api_key
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._client: Any = None

    @property
    def model_id(self) -> str:
        return self._model

    def _client_(self) -> Any:
        if self._client is None:
            from google import genai  # lazy (extra: gemini)

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _generate(self, *, contents: str, config: Any) -> Any:
        """Call Gemini, backing off on 429 RESOURCE_EXHAUSTED rather than failing.

        Free-tier keys cap requests per minute; on a quota error we wait for the
        window to reset (capped exponential backoff) and retry, so a long run
        degrades to "slow" instead of crashing. Other errors propagate.
        """
        import time

        from google.genai import errors as genai_errors  # lazy

        delay = 8.0
        for attempt in range(5):
            try:
                return self._client_().models.generate_content(
                    model=self._model, contents=contents, config=config
                )
            except genai_errors.ClientError as exc:
                if getattr(exc, "code", None) != 429 or attempt == 4:
                    raise
                time.sleep(delay)
                delay = min(delay * 2, 60.0)
        raise RuntimeError("unreachable")  # pragma: no cover

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        from google.genai import types  # lazy

        # JSON mode + the schema described in the prompt is more robust than the
        # strict response_schema, which rejects nested constraints (maxLength,
        # ge/le). Output is still re-validated and verbatim-checked downstream.
        contents = (
            f"{prompt}\n\nReturn ONLY a JSON object conforming to this JSON Schema "
            f"(no markdown, no commentary):\n{json.dumps(schema.model_json_schema())}"
        )
        resp = self._generate(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                max_output_tokens=self._max_tokens,
                temperature=self._temperature,
            ),
        )
        # Normalise a malformed/truncated provider payload to ValueError so it is
        # treated as provider misbehaviour (fallback-eligible per the FallbackLlm
        # contract) instead of crashing the run with a raw JSONDecodeError. A
        # MAX_TOKENS finish reason means the JSON was cut mid-string — surface that
        # explicitly so the cause is diagnosable (and raise the ceiling, above).
        finish = _finish_reason(resp)
        text = (resp.text or "").strip()
        try:
            payload = cast("dict[str, object]", json.loads(text or "{}"))
        except json.JSONDecodeError as exc:
            hint = " (response truncated at max_output_tokens)" if finish == "MAX_TOKENS" else ""
            raise ValueError(f"Gemini returned non-JSON output{hint}: {exc}") from exc
        um = getattr(resp, "usage_metadata", None)
        usage = LlmUsage(
            input_tokens=getattr(um, "prompt_token_count", 0) or 0,
            output_tokens=getattr(um, "candidates_token_count", 0) or 0,
            model=self._model,
        )
        return payload, usage
