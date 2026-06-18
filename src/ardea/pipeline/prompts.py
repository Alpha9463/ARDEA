"""Backwards-compatible re-export of the LLM mapping contract.

The contract lives in :mod:`ardea.llm_contract` (top level) to avoid an import
cycle through the composition root; this module re-exports it for callers that
expect it under ``ardea.pipeline.prompts``.
"""

from ardea.llm_contract import (
    CAND_CLOSE,
    CAND_OPEN,
    CHUNK_CLOSE,
    CHUNK_OPEN,
    MAPPING_SYSTEM,
    LlmMappingResponse,
    LlmProvision,
    build_mapping_prompt,
)

__all__ = [
    "CAND_CLOSE",
    "CAND_OPEN",
    "CHUNK_CLOSE",
    "CHUNK_OPEN",
    "MAPPING_SYSTEM",
    "LlmMappingResponse",
    "LlmProvision",
    "build_mapping_prompt",
]
