# 0003 — Postgres source-of-truth + Neo4j discovery graph

**Status:** Accepted · 2026-06-13 · **Amended 2026-07-14 — Postgres deferred, Neo4j dormant**

## Context
ARDEA must store provenance (country → document → article → provision →
indicator + citations), embeddings for the semantic filter, and discoverable
cross-references (amending acts, subsidiary regs, cross-jurisdiction similarity).
Options weighed: Neo4j-only, Postgres+pgvector-only, or both.

## Decision
**Postgres 16 + pgvector** is the ACID source-of-truth (documents, provisions,
citations, runs, embeddings); export reads from it. **Neo4j** is an *optional*
projection that materialises the discovery graph
(`REFERENCES`/`MAPS_TO`/`SIMILAR_PROVISION`) for reference-chasing and the
cross-jurisdiction differentiator. Both sit behind `StorePort`.

## Rationale
Postgres is boring, permissively licensed, universally understood by judges, and
trivially exportable. The graph genuinely helps discovery, but keeping it as a
projection means the system still runs (and ships output) if Neo4j is absent —
no demo fragility on the critical path.

## Consequences
- Two stores to operate in the full profile; the offline/default profile uses an
  in-memory store and needs neither.
- A sync step (Postgres → Neo4j) is required when the graph is enabled
  (roadmap step 6).

## Amendment (2026-07-14)
Reality check against the shipped code: the Round-1 pipeline runs entirely on
the in-memory `StorePort` default — no Postgres/pgvector store adapter was ever
implemented, and the Neo4j projection adapter (`adapters/graph`) exists with
tests but is not wired into the runner. The durable-store half of this decision
is therefore **deferred beyond Round 1** (per-run outputs are the exportable
record; a durable store adds nothing the rubric scores). `infra/docker-compose.yml`
now keeps `postgres`/`neo4j` behind opt-in `store`/`graph` profiles so the
default stack matches what the code actually uses. `StorePort` remains the seam
for reinstating the plan unchanged.
