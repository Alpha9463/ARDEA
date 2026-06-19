"""Pure discovery-graph builder + similarity edges."""

from __future__ import annotations

from ardea.domain.graph import (
    EdgeKind,
    NodeType,
    add_similarity_edges,
    build_discovery_graph,
    indicator_key,
    provision_key,
)
from ardea.domain.models import (
    Document,
    DocumentType,
    ProvisionMapping,
    ReviewStatus,
    SourceSpan,
    VerifiedMapping,
)


def _doc(doc_id: str = "d1", title: str = "Personal Data Protection Act 2012") -> Document:
    return Document(
        id=doc_id,
        country="SG",
        source_url="https://sso.agc.gov.sg/",
        title=title,
        doc_type=DocumentType.HTML,
        text="x" * 50,
    )


def _vm(
    status: ReviewStatus,
    *,
    article: str = "Section 26",
    code: str = "P6-I1",
    confidence: float = 0.9,
    doc_id: str = "d1",
) -> VerifiedMapping:
    return VerifiedMapping(
        document_id=doc_id,
        mapping=ProvisionMapping(
            indicator_code=code,
            confidence=confidence,
            source_span=SourceSpan(
                article_ref=article, char_start=0, char_end=10, verbatim_excerpt="some excerpt here"
            ),
        ),
        status=status,
        verbatim_ok=True,
    )


def test_maps_to_edge_from_verified_mapping() -> None:
    graph = build_discovery_graph("sg", [_vm(ReviewStatus.AUTO_ACCEPT)], [_doc()])
    edges = [e for e in graph.edges if e.kind is EdgeKind.MAPS_TO]
    assert len(edges) == 1
    law = "Personal Data Protection Act 2012"
    assert edges[0].src == provision_key("SG", law, "Section 26")
    assert edges[0].dst == indicator_key("P6-I1")
    assert edges[0].props["confidence"] == "0.90"


def test_rejected_mappings_are_excluded() -> None:
    graph = build_discovery_graph(
        "SG", [_vm(ReviewStatus.REJECTED), _vm(ReviewStatus.AUTO_ACCEPT)], [_doc()]
    )
    assert len(graph.edges) == 1  # only the accepted one
    assert {n.type for n in graph.nodes} == {NodeType.LAW, NodeType.PROVISION, NodeType.INDICATOR}


def test_provision_carries_discovery_tag() -> None:
    graph = build_discovery_graph("SG", [_vm(ReviewStatus.REVIEW)], [_doc()])
    prov = next(n for n in graph.nodes if n.type is NodeType.PROVISION)
    assert prov.props["discovery_tag"] == "NEW"


def test_same_provision_is_deduped_across_mappings() -> None:
    # Two indicators mapped to the same article -> one provision node, two edges.
    graph = build_discovery_graph(
        "SG",
        [_vm(ReviewStatus.AUTO_ACCEPT, code="P6-I1"), _vm(ReviewStatus.AUTO_ACCEPT, code="P6-I2")],
        [_doc()],
    )
    provisions = [n for n in graph.nodes if n.type is NodeType.PROVISION]
    assert len(provisions) == 1
    assert len([e for e in graph.edges if e.kind is EdgeKind.MAPS_TO]) == 2


def test_article_ref_variants_collapse_to_one_provision() -> None:
    # "Section 26" and "s. 26" are the same provision after normalisation.
    graph = build_discovery_graph(
        "SG",
        [
            _vm(ReviewStatus.AUTO_ACCEPT, article="Section 26", code="P6-I1"),
            _vm(ReviewStatus.AUTO_ACCEPT, article="s. 26", code="P6-I2"),
        ],
        [_doc()],
    )
    assert len([n for n in graph.nodes if n.type is NodeType.PROVISION]) == 1


def test_similarity_edges_respect_threshold() -> None:
    graph = build_discovery_graph("SG", [_vm(ReviewStatus.AUTO_ACCEPT)], [_doc()])
    a, b, c = "prov:SG|a", "prov:SG|b", "prov:SG|c"
    embeddings = {a: [1.0, 0.0], b: [1.0, 0.0], c: [0.0, 1.0]}  # a≈b, c orthogonal
    add_similarity_edges(graph, embeddings, threshold=0.9)
    sims = [e for e in graph.edges if e.kind is EdgeKind.SIMILAR_PROVISION]
    assert len(sims) == 1
    assert {sims[0].src, sims[0].dst} == {a, b}
    assert sims[0].props["score"] == "1.000"
