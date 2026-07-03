"""LLM-swap guardrails: an unknown ``ARDEA_LLM`` value must fail loudly, never
silently degrade to the stub (a swap a judge THINKS worked but didn't).
"""

from __future__ import annotations

import pytest

from ardea.adapters.llm import StubLlm
from ardea.config import get_settings
from ardea.container import UnknownLlmProfileError, _llm_from_profile

_PROFILES = {
    "gemini": {"adapter": "gemini", "model": "gemini-2.5-flash"},
    "ollama": {"adapter": "ollama", "model": "qwen2.5:7b-instruct"},
}


def test_unknown_profile_raises_with_valid_names() -> None:
    with pytest.raises(UnknownLlmProfileError) as exc_info:
        _llm_from_profile("olama", _PROFILES, get_settings(), model_override=None)
    msg = str(exc_info.value)
    assert "olama" in msg
    assert "gemini" in msg and "ollama" in msg  # lists the real profiles


def test_adapter_name_used_as_profile_name_is_rejected() -> None:
    # 'openai_compatible' is an ADAPTER, not a PROFILE — must not silently stub.
    with pytest.raises(UnknownLlmProfileError):
        _llm_from_profile("openai_compatible", _PROFILES, get_settings(), model_override=None)


def test_stub_is_still_a_valid_explicit_choice() -> None:
    llm = _llm_from_profile("stub", _PROFILES, get_settings(), model_override=None)
    assert isinstance(llm, StubLlm)
