"""Verifier adapters — the independent second opinion (VerifierPort).

* ``NoopVerifier``  — abstains (returns None). The deterministic verbatim
  string-match in the domain core is always on; this just adds no extra signal.
* ``DebertaVerifier`` — zero-shot NLI cross-check (DeBERTa-v3-MNLI) that the
  provision text *entails* the indicator definition. Disagreement with the LLM
  routes the mapping to the CONFLICT queue. Lazy import (extra: verify).
"""

from __future__ import annotations


class NoopVerifier:
    """VerifierPort that always abstains."""

    def agrees(self, text: str, indicator_code: str, indicator_definition: str) -> bool | None:
        return None


class DebertaVerifier:
    """VerifierPort using a zero-shot NLI model as a correlated-error guard."""

    def __init__(
        self, model: str = "MoritzLaurer/deberta-v3-large-zeroshot-v2.0", threshold: float = 0.5
    ):
        self._model_name = model
        self._threshold = threshold
        self._pipe: object | None = None

    def _ensure(self) -> object:
        if self._pipe is None:
            from transformers import pipeline  # lazy (extra: oss)

            self._pipe = pipeline("zero-shot-classification", model=self._model_name)
        return self._pipe

    def agrees(self, text: str, indicator_code: str, indicator_definition: str) -> bool | None:
        pipe = self._ensure()
        hypothesis = f"This provision concerns: {indicator_definition}"
        result = pipe(text, candidate_labels=[hypothesis, "unrelated regulatory text"])  # type: ignore[operator]
        scores = dict(zip(result["labels"], result["scores"], strict=True))
        return bool(scores.get(hypothesis, 0.0) >= self._threshold)
