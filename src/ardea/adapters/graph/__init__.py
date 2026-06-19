"""Graph adapters (GraphPort) — the discovery-graph projection.

* ``InMemoryGraph`` — offline-safe default; adjacency in a dict. Lets the
  reference-chasing / similarity queries run with no external service, so the
  pipeline ships output even when Neo4j is absent (ADR 0003).
* ``Neo4jGraph`` — materialises the same nodes/edges in Neo4j for interactive
  reference-chasing and the cross-jurisdiction differentiator. Lazy driver
  (extra: ``graph``); selected with ``ARDEA_GRAPH=neo4j``.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from ardea.domain.graph import DiscoveryGraph, EdgeKind, GraphEdge, GraphNode


class InMemoryGraph:
    """GraphPort backed by process memory. Deduplicates on project."""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._out: dict[str, dict[tuple[str, str], GraphEdge]] = {}

    def project(self, graph: DiscoveryGraph) -> None:
        for node in graph.nodes:
            existing = self._nodes.get(node.key)
            if existing is None or (not existing.label and node.label):
                self._nodes[node.key] = node
        for edge in graph.edges:
            self._out.setdefault(edge.src, {})[(edge.kind.value, edge.dst)] = edge

    def neighbors(self, key: str, kind: EdgeKind | None = None) -> list[GraphEdge]:
        edges = self._out.get(key, {}).values()
        return [e for e in edges if kind is None or e.kind is kind]

    def chase(self, key: str, *, max_hops: int = 2) -> list[GraphNode]:
        """Breadth-first reference-chase from ``key``, up to ``max_hops`` edges.

        Returns the reachable nodes (excluding the start), nearest first.
        """
        seen: set[str] = {key}
        out: list[GraphNode] = []
        queue: deque[tuple[str, int]] = deque([(key, 0)])
        while queue:
            current, hops = queue.popleft()
            if hops >= max_hops:
                continue
            for edge in self._out.get(current, {}).values():
                if edge.dst in seen:
                    continue
                seen.add(edge.dst)
                node = self._nodes.get(edge.dst)
                if node is not None:
                    out.append(node)
                queue.append((edge.dst, hops + 1))
        return out

    def nodes(self) -> list[GraphNode]:
        return list(self._nodes.values())

    def close(self) -> None:  # nothing to release
        return None


class Neo4jGraph:
    """GraphPort backed by Neo4j. Driver connects lazily on first use (extra: graph).

    Nodes are stored as a single ``:Entity`` label keyed by ``key`` (the node
    ``type`` is a property), and edges as ``:REL`` carrying their ``kind`` — so no
    APOC/dynamic-label plugin is needed for either projection or traversal.
    """

    def __init__(self, uri: str, user: str, password: str) -> None:
        self._uri = uri
        self._auth = (user, password)
        self._driver: Any = None

    def _driver_(self) -> Any:
        if self._driver is None:
            from neo4j import GraphDatabase  # lazy (extra: graph)

            self._driver = GraphDatabase.driver(self._uri, auth=self._auth)
        return self._driver

    def project(self, graph: DiscoveryGraph) -> None:
        with self._driver_().session() as session:
            for node in graph.nodes:
                session.run(
                    "MERGE (n:Entity {key: $key}) "
                    "SET n.type = $type, n.label = $label, n.country = $country, n += $props",
                    key=node.key,
                    type=node.type.value,
                    label=node.label,
                    country=node.country,
                    props=node.props,
                )
            for edge in graph.edges:
                session.run(
                    "MERGE (a:Entity {key: $src}) MERGE (b:Entity {key: $dst}) "
                    "MERGE (a)-[r:REL {kind: $kind}]->(b) SET r += $props",
                    src=edge.src,
                    dst=edge.dst,
                    kind=edge.kind.value,
                    props=edge.props,
                )

    def neighbors(self, key: str, kind: EdgeKind | None = None) -> list[GraphEdge]:
        cypher = (
            "MATCH (a:Entity {key: $key})-[r:REL]->(b:Entity) "
            "WHERE $kind IS NULL OR r.kind = $kind "
            "RETURN r.kind AS kind, a.key AS src, b.key AS dst, properties(r) AS props"
        )
        with self._driver_().session() as session:
            result = session.run(cypher, key=key, kind=kind.value if kind else None)
            return [
                GraphEdge(
                    kind=EdgeKind(rec["kind"]),
                    src=rec["src"],
                    dst=rec["dst"],
                    props={k: str(v) for k, v in (rec["props"] or {}).items() if k != "kind"},
                )
                for rec in result
            ]

    def chase(self, key: str, *, max_hops: int = 2) -> list[GraphNode]:
        hops = max(1, int(max_hops))  # interpolated (not a literal) — bounded int only
        cypher = (
            f"MATCH (a:Entity {{key: $key}})-[:REL*1..{hops}]->(b:Entity) "
            "RETURN DISTINCT b.key AS key, b.type AS type, b.label AS label, "
            "b.country AS country"
        )
        with self._driver_().session() as session:
            result = session.run(cypher, key=key)
            from ardea.domain.graph import NodeType

            return [
                GraphNode(
                    key=rec["key"],
                    type=NodeType(rec["type"]),
                    label=rec["label"] or "",
                    country=rec["country"] or "",
                )
                for rec in result
            ]

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None
