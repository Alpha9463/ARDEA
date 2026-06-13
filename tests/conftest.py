"""Test configuration — force the offline adapter profiles.

Environment variables take precedence over any developer ``.env``, so the suite
is hermetic: stub LLM, hash embeddings, fixture crawler, seed search, in-memory
store. No API keys or network required.
"""

from __future__ import annotations

import os

import pytest

_OFFLINE_ENV = {
    "ARDEA_LLM": "stub",
    "ARDEA_EMBED": "hash",
    "ARDEA_CRAWLER": "fixture",
    "ARDEA_SEARCH": "seed",
    "ARDEA_STORE": "memory",
    "ARDEA_VERIFIER": "noop",
    "ARDEA_TAXONOMY": "guide",
}


@pytest.fixture(autouse=True, scope="session")
def _force_offline_profiles() -> None:
    for key, value in _OFFLINE_ENV.items():
        os.environ[key] = value
    from ardea.config.settings import get_settings

    get_settings.cache_clear()
