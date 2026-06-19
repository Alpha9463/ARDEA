"""Graph adapters: in-memory query behaviour + Neo4j selection/contract."""

from __future__ import annotations

import pytest

from ardea.adapters.graph import InMemoryGraph, Neo4jGraph
from ardea.config.settings import Settings
from ardea.container import _build_graph
from ardea.domain.graph import DiscoveryGraph, EdgeKind, GraphEdge, GraphNode, NodeType
from ardea.ports import GraphPort

# A small chain:  law -REFERENCES-> actA -REFERENCES-> actB,  plus prov -MAPS_TO-> ind
_LAW, _A, _B = "law:SG|root", "law:SG|a", "law:SG|b"
_PROV, _IND = "prov:SG|p", "ind:P6-I1"


def _graph() -> DiscoveryGraph:
    def n(key: str, t: NodeType) -> GraphNode:
        return GraphNode(key=key, type=t, label=key, country="SG")

    return DiscoveryGraph(
        nodes=[
            n(_LAW, NodeType.LAW),
            n(_A, NodeType.LAW),
            n(_B, NodeType.LAW),
            n(_PROV, NodeType.PROVISION),
            n(_IND, NodeType.INDICATOR),
        ],
        edges=[
            GraphEdge(kind=EdgeKind.REFERENCES, src=_LAW, dst=_A),
            GraphEdge(kind=EdgeKind.REFERENCES, src=_A, dst=_B),
            GraphEdge(kind=EdgeKind.MAPS_TO, src=_PROV, dst=_IND),
        ],
    )


def test_inmemory_satisfies_graph_port() -> None:
    assert isinstance(InMemoryGraph(), GraphPort)


def test_neighbors_filters_by_kind() -> None:
    g = InMemoryGraph()
    g.project(_graph())
    assert {e.dst for e in g.neighbors(_LAW)} == {_A}
    assert g.neighbors(_LAW, kind=EdgeKind.MAPS_TO) == []
    assert {e.dst for e in g.neighbors(_PROV, kind=EdgeKind.MAPS_TO)} == {_IND}


def test_chase_is_bounded_by_hops() -> None:
    g = InMemoryGraph()
    g.project(_graph())
    one_hop = {n.key for n in g.chase(_LAW, max_hops=1)}
    assert one_hop == {_A}  # B is two hops away
    two_hops = {n.key for n in g.chase(_LAW, max_hops=2)}
    assert two_hops == {_A, _B}


def test_project_is_idempotent() -> None:
    g = InMemoryGraph()
    g.project(_graph())
    g.project(_graph())  # second projection must not duplicate edges
    assert len(g.neighbors(_LAW)) == 1


def test_build_graph_is_config_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default is the offline in-memory graph; ARDEA_GRAPH=neo4j selects Neo4j
    # without connecting (the driver is lazy).
    assert isinstance(_build_graph(Settings()), InMemoryGraph)
    monkeypatch.setenv("ARDEA_GRAPH", "neo4j")
    built = _build_graph(Settings())
    assert isinstance(built, Neo4jGraph)
    assert built._driver is None  # constructed but not connected
