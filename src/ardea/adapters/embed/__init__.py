"""Embedding adapters (Pass-1 semantic filter).

* ``HashEmbedding``        — deterministic, dependency-free hashing vectoriser.
                             Offline-safe and reproducible; good enough to
                             exercise the cosine filter in tests and the slice.
* ``SentenceTransformer``  — real semantic embeddings (BGE-M3) for accuracy runs.
"""

from __future__ import annotations

import hashlib
import math
import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two equal-length vectors."""
    if len(a) != len(b):
        raise ValueError("vector length mismatch")
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class HashEmbedding:
    """EmbeddingPort: a deterministic bag-of-words hashing vectoriser."""

    def __init__(self, dim: int = 256):
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for tok in _TOKEN_RE.findall(text.lower()):
            h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "little")
            idx = h % self._dim
            sign = 1.0 if (h >> 1) & 1 else -1.0
            vec[idx] += sign
        return vec

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class SentenceTransformerEmbedding:
    """EmbeddingPort backed by sentence-transformers (lazy import; extra: embed)."""

    def __init__(self, model: str = "BAAI/bge-m3", dim: int = 1024):
        self._model_name = model
        self._dim = dim
        self._model: object | None = None

    @property
    def dim(self) -> int:
        return self._dim

    def _ensure(self) -> object:
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # lazy

            self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._ensure()
        vectors = model.encode(texts, normalize_embeddings=True)  # type: ignore[attr-defined]
        return [list(map(float, v)) for v in vectors]
