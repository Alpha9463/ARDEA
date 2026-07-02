"""Pass-1 candidate ranking: semantics dominate keyword overlap (#45).

The "State Water Supply Fund" trap — an irrelevant clause that merely shares
vocabulary must not outrank a semantically relevant indicator. We drive
_rank_candidates with crafted unit vectors (so cosine is exact) and a controlled
threshold, asserting the separated semantic/keyword sub-scores, the semantic-tier
ordering, the keyword-only floor gate, and that the gate is INERT when no semantic
match exists (preserving the offline keyword recall-guard).
"""

from __future__ import annotations

from types import SimpleNamespace

from ardea.pipeline.nodes import _rank_candidates

_THRESHOLD = 0.45  # matches the guide profile; floor = 0.45 * 0.6 = 0.27


def _spec(code: str, keywords: list[str]) -> SimpleNamespace:
    return SimpleNamespace(code=code, keywords=keywords)


def _container(chunk_vec: list[float]) -> SimpleNamespace:
    # embed([chunk.text]) -> [chunk_vec]; registry exposes the threshold.
    return SimpleNamespace(
        embedder=SimpleNamespace(embed=lambda _texts: [chunk_vec]),
        registry=SimpleNamespace(semantic_threshold=_THRESHOLD),
    )


def test_keyword_only_clause_cannot_outrank_semantic_match() -> None:
    chunk = SimpleNamespace(text="transfer of personal data to a place outside the country")
    specs = [
        _spec("REL", ["transfer"]),  # semantic hit AND keyword hit
        _spec("KW_HI", ["personal data"]),  # keyword-only, semantic 0.35 (above floor)
        _spec("KW_LO", ["country"]),  # keyword-only, semantic 0.0 (below floor) -> gated
    ]
    chunk_vec = [1.0, 0.0]
    spec_vectors = [
        [1.0, 0.0],  # cos 1.00 -> semantic match
        [0.35, 0.9367],  # cos ~0.35 -> above floor, below threshold
        [0.0, 1.0],  # cos 0.00 -> below floor
    ]
    ranked = _rank_candidates(_container(chunk_vec), chunk, specs, spec_vectors)
    codes = [c.spec.code for c in ranked]

    assert codes[0] == "REL"  # the semantic match ranks first
    assert "KW_LO" not in codes  # below-floor keyword coincidence is gated out
    assert "KW_HI" in codes and codes.index("REL") < codes.index("KW_HI")  # never outranks
    # Sub-scores are exposed and separated.
    rel = ranked[0]
    assert rel.semantic >= _THRESHOLD
    assert rel.keyword == 1.0
    kw_hi = next(c for c in ranked if c.spec.code == "KW_HI")
    assert kw_hi.semantic < _THRESHOLD and kw_hi.keyword == 1.0


def test_floor_gate_is_inert_without_a_semantic_match() -> None:
    """Offline-like: no candidate reaches the threshold, so the keyword recall-guard
    is preserved — every keyword-matched indicator is kept (none gated)."""
    chunk = SimpleNamespace(text="transfer of personal data overseas")
    specs = [_spec("A", ["transfer"]), _spec("B", ["personal data"])]
    chunk_vec = [1.0, 0.0]
    spec_vectors = [[0.2, 0.98], [0.0, 1.0]]  # cos 0.2 and 0.0 — both below threshold
    ranked = _rank_candidates(_container(chunk_vec), chunk, specs, spec_vectors)
    codes = {c.spec.code for c in ranked}
    assert codes == {"A", "B"}  # nothing gated when there is no semantic signal
    # Ranked by final_rank: A (higher cosine) before B.
    assert [c.spec.code for c in ranked] == ["A", "B"]


def test_two_semantic_matches_break_ties_on_keyword() -> None:
    chunk = SimpleNamespace(text="cross-border transfer of personal data")
    specs = [_spec("S1", ["nomatch"]), _spec("S2", ["transfer"])]
    chunk_vec = [1.0, 0.0]
    spec_vectors = [[1.0, 0.0], [1.0, 0.0]]  # identical cosine 1.0 -> tie broken by keyword
    ranked = _rank_candidates(_container(chunk_vec), chunk, specs, spec_vectors)
    assert [c.spec.code for c in ranked] == ["S2", "S1"]  # S2 also keyword-hits -> ranks first


def test_run_surfaces_ranking_subscores_and_model_provenance() -> None:
    """A full run attaches the Pass-1 ranking sub-scores and the serving model to
    every mapped row, so the demo can reveal WHY each indicator was a candidate and
    WHICH model produced the mapping (primary vs open-weights fallback)."""
    from ardea.config import get_settings
    from ardea.container import build_container
    from ardea.domain.models import Pillar
    from ardea.pipeline import run_pipeline

    result = run_pipeline(build_container(get_settings()), "SG", Pillar.CROSS_BORDER)
    # Pass-1 ranking + model provenance applies to MAPPED rows; synthesized rows —
    # third-party TAPED citations (6.5) and no-evidence absence rows (#49) — are
    # reference-derived, not model-mapped, and carry no ranking sub-scores.
    mapped = [
        r for r in result.rows if r.served_by not in ("taped-reference", "absence-synthesis")
    ]
    assert mapped
    for row in mapped:
        assert row.served_by == "stub-deterministic-v1"  # offline mapper provenance
        assert row.semantic_score is not None  # Pass-1 cosine surfaced
        assert row.keyword_score is not None and 0.0 <= row.keyword_score <= 1.0
