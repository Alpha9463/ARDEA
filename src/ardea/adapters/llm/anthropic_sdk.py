"""Anthropic-SDK LLM adapter — one code path for Claude and DeepSeek.

DeepSeek exposes an Anthropic-compatible endpoint, so the same adapter drives
both by swapping ``base_url`` + ``model``. Structured output is enforced via the
Messages API tool-use mechanism: we register a single tool whose ``input_schema``
is the Pydantic JSON schema and force the model to call it, guaranteeing
schema-valid JSON (the verbatim excerpt is still re-verified downstream).
"""

from __future__ import annotations

from typing import Any, cast

from pydantic import BaseModel

from ardea.ports import LlmUsage

_TOOL_NAME = "emit_mappings"


class AnthropicLlm:
    """LlmPort backed by the Anthropic Python SDK (Claude or DeepSeek)."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None = None,
        base_url: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ):
        from anthropic import Anthropic  # lazy (extra: llm)

        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        kwargs: dict[str, Any] = {}
        if api_key:
            kwargs["api_key"] = api_key
        if base_url:
            kwargs["base_url"] = base_url
        self._client = Anthropic(**kwargs)

    @property
    def model_id(self) -> str:
        return self._model

    def structured_generate(
        self, *, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[dict[str, object], LlmUsage]:
        tool = {
            "name": _TOOL_NAME,
            "description": "Return the structured indicator mappings.",
            "input_schema": schema.model_json_schema(),
        }
        # cast(Any): the SDK's messages.create has a large overload set that mypy
        # can only resolve when the `anthropic` extra is installed — CI runs
        # WITHOUT it (lazy import above), so a typed call or a type-ignore is
        # wrong in one environment or the other. The response is duck-typed below.
        create = cast(Any, self._client.messages.create)
        message = create(
            model=self._model,
            max_tokens=self._max_tokens,
            temperature=self._temperature,
            system=system,
            tools=[tool],
            tool_choice={"type": "tool", "name": _TOOL_NAME},
            messages=[{"role": "user", "content": prompt}],
        )
        payload: dict[str, object] = {}
        for block in message.content:
            if getattr(block, "type", None) == "tool_use" and block.name == _TOOL_NAME:
                payload = cast(dict[str, object], block.input)
                break
        usage = LlmUsage(
            input_tokens=getattr(message.usage, "input_tokens", 0),
            output_tokens=getattr(message.usage, "output_tokens", 0),
            model=self._model,
        )
        return payload, usage
