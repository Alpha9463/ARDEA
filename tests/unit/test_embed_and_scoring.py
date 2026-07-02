"""Hash embedding determinism/cosine and the Zone-3 scorer's basic logic."""

from __future__ import annotations

from ardea.adapters.embed import HashEmbedding, cosine
from ardea.config import load_indicator_registry
from ardea.domain.models import Coverage, DataType
from ardea.domain.scoring import Evidence, score_indicator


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


# --- 7.4: the four-level DPO/DPIA scale is IMPLEMENTED, not just declared (#48) --
# The config pins {1, 0.5, 0.25, 0}; these pin that score_indicator actually
# produces each level (the generic graded scale could only ever yield 1 / 0.5).


def _p7i4():
    spec = load_indicator_registry("guide").get("P7-I4")
    assert spec is not None and set(spec.scoring) == {"1", "0.5", "0.25", "0"}
    return spec


def test_seven_four_dpo_horizontal_scores_one() -> None:
    ev = [
        Evidence("shall appoint a Data Protection Officer", Coverage.HORIZONTAL, DataType.PERSONAL)
    ]
    assert score_indicator(_p7i4(), ev).score == 1.0


def test_seven_four_dpo_sectoral_scores_half() -> None:
    ev = [
        Evidence(
            "a bank shall appoint a Data Protection Officer", Coverage.SECTORAL, DataType.PERSONAL
        )
    ]
    assert score_indicator(_p7i4(), ev).score == 0.5


def test_seven_four_dpia_only_scores_quarter() -> None:
    """The level the generic graded scale can never reach: a DPIA duty with NO DPO."""
    ev = [Evidence("shall carry out a data protection impact assessment", Coverage.HORIZONTAL)]
    assert score_indicator(_p7i4(), ev).score == 0.25


def test_seven_four_no_requirement_scores_zero() -> None:
    assert score_indicator(_p7i4(), []).score == 0.0
