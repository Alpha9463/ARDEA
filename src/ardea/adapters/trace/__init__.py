"""Trace adapters (TracePort) — observability sink.

``NoopTrace`` is the offline default. A Langfuse-backed adapter (self-hosted,
plan §5/L6) plugs in here for full LLM observability without changing callers.
"""

from __future__ import annotations


class NoopTrace:
    """TracePort that discards events."""

    def event(self, name: str, **fields: object) -> None:
        return None
