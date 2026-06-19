"""Discovery-graph value types and a pure projection builder.

ADR 0003 makes Neo4j an *optional projection* of a discovery graph with three
relationships:

* ``MAPS_TO`` — provision → indicator (built here, from verified mappings).
* ``SIMILAR_PROVISION`` — provision ↔ provision by embedding similarity, the
  cross-jurisdiction differentiator (:func:`add_similarity_edges`).
* ``REFERENCES`` — provision/law → the laws it cites. The reference-chaser that
  produces these lives with the discovery agent; this module keeps the edge kind
  in the contract so the projection adapters handle it, and a thin wiring step
  populates it once that chaser is on ``main``.

The graph is built here as plain values (no graph driver), then handed to a
:class:`ardea.ports.GraphPort` to persist. Keeping the build pure means it is
fully unit-testable and the pipeline still ships output when no graph is wired.
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, Field

from ardea.adapters.embed import cosine
from ardea.domain.discovery import normalize_article_ref
from ardea.domain.models import Document, ReviewStatus, VerifiedMapping


class EdgeKind(StrEnum):
    REFERENCES = "REFERENCES"
    MAPS_TO = "MAPS_TO"
    SIMILAR_PROVISION = "SIMILAR_PROVISION"


class NodeType(StrEnum):
    PROVISION = "Provision"
    INDICATOR = "Indicator"
    LAW = "Law"


class GraphNode(BaseModel):
    key: str
    type: NodeType
    label: str = ""
    country: str = ""
    props: dict[str, str] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    kind: EdgeKind
    src: str
    dst: str
    props: dict[str, str] = Field(default_factory=dict)


class DiscoveryGraph(BaseModel):
    """A deduplicated bag of nodes and edges, ready to project into a store."""

    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


def _law_norm(law: str) -> str:
    return re.sub(r"\s+", " ", law.strip().lower())


def law_key(country: str, law: str) -> str:
    return f"law:{country.strip().upper()}|{_law_norm(law)}"


def provision_key(country: str, law: str, article_ref: str) -> str:
    return f"prov:{country.strip().upper()}|{_law_norm(law)}|{normalize_article_ref(article_ref)}"


def indicator_key(code: str) -> str:
    return f"ind:{code.strip().upper()}"


class _Builder:
    """Accumulates nodes/edges with dedup by key / (kind, src, dst)."""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._edges: dict[tuple[str, str, str], GraphEdge] = {}

    def node(self, node: GraphNode) -> str:
        existing = self._nodes.get(node.key)
        # First write wins, except a real label upgrades an earlier placeholder.
        if existing is None or (not existing.label and node.label):
            self._nodes[node.key] = node
        return node.key

    def edge(self, edge: GraphEdge) -> None:
        self._edges.setdefault((edge.kind.value, edge.src, edge.dst), edge)

    def build(self) -> DiscoveryGraph:
        return DiscoveryGraph(nodes=list(self._nodes.values()), edges=list(self._edges.values()))


def build_discovery_graph(
    country: str,
    verified: list[VerifiedMapping],
    documents: list[Document],
) -> DiscoveryGraph:
    """Project verified mappings into a discovery graph (provisions → indicators).

    Rejected mappings (failed verbatim verification) are excluded — the graph
    only ever holds citable evidence. Law nodes anchor each provision so that
    REFERENCES edges (added downstream) have somewhere to attach.
    """
    country = country.upper()
    docs_by_id = {d.id: d for d in documents}
    b = _Builder()

    for vm in verified:
        if vm.status is ReviewStatus.REJECTED:
            continue
        doc = docs_by_id.get(vm.document_id)
        law_name = doc.title if doc and doc.title else vm.document_id
        article = vm.mapping.source_span.article_ref

        b.node(
            GraphNode(
                key=law_key(country, law_name), type=NodeType.LAW, label=law_name, country=country
            )
        )
        prov = b.node(
            GraphNode(
                key=provision_key(country, law_name, article),
                type=NodeType.PROVISION,
                label=article,
                country=country,
                props={"discovery_tag": vm.discovery_tag.value, "law": law_name},
            )
        )
        ind = b.node(
            GraphNode(
                key=indicator_key(vm.mapping.indicator_code),
                type=NodeType.INDICATOR,
                label=vm.mapping.indicator_code,
            )
        )
        b.edge(
            GraphEdge(
                kind=EdgeKind.MAPS_TO,
                src=prov,
                dst=ind,
                props={"confidence": f"{vm.mapping.confidence:.2f}", "status": vm.status.value},
            )
        )

    return b.build()


def add_similarity_edges(
    graph: DiscoveryGraph,
    embeddings: dict[str, list[float]],
    *,
    threshold: float = 0.85,
) -> DiscoveryGraph:
    """Add ``SIMILAR_PROVISION`` edges between provisions whose embeddings are
    close. ``embeddings`` maps provision keys → vectors. Symmetric: one edge per
    unordered pair scoring at/above ``threshold``. Returns the same graph for
    chaining. This is the seam for cross-jurisdiction similarity once a run spans
    multiple economies.
    """
    keys = list(embeddings)
    seen = {(e.kind.value, e.src, e.dst) for e in graph.edges}
    for i, a in enumerate(keys):
        for b_key in keys[i + 1 :]:
            score = cosine(embeddings[a], embeddings[b_key])
            if score < threshold:
                continue
            edge_id = (EdgeKind.SIMILAR_PROVISION.value, a, b_key)
            if edge_id in seen:
                continue
            seen.add(edge_id)
            graph.edges.append(
                GraphEdge(
                    kind=EdgeKind.SIMILAR_PROVISION,
                    src=a,
                    dst=b_key,
                    props={"score": f"{score:.3f}"},
                )
            )
    return graph
