"""Hash embedding determinism/cosine and the Zone-3 scorer's basic logic."""

from __future__ import annotations

from ardea.adapters.embed import HashEmbedding, cosine
from ardea.config import load_indicator_registry
from ardea.domain.scoring import score_indicator


def test_hash_embedding_is_deterministic() -> None:
    emb = HashEmbedding(dim=128)
    a = emb.embed(["personal data transfer abroad"])[0]
    b = emb.embed(["personal data transfer abroad"])[0]
    assert a == b
    assert len(a) == 128


def test_cosine_self_similarity_is_one() -> None:
    emb = HashEmbedding()
    v = emb.embed(["cross-border data flows"])[0]
    assert abs(cosine(v, v) - 1.0) < 1e-9


def test_absence_indicator_scores_one_when_no_evidence() -> None:
    reg = load_indicator_registry("guide")
    spec = reg.get("P7-I1")  # "Lack of comprehensive legal framework..."
    assert spec is not None
    result = score_indicator(spec, [])
    assert result.score == 1.0


def test_absence_indicator_scores_zero_with_horizontal_framework() -> None:
    reg = load_indicator_registry("guide")
    spec = reg.get("P7-I1")
    assert spec is not None
    evidence = ["This Act applies to any organisation across sectors handling personal data."]
    result = score_indicator(spec, evidence)
    assert result.score == 0.0
