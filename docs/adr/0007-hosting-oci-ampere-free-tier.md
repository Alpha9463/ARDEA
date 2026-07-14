# 0007 — Host the live stack on OCI Ampere A1 (Always Free)

**Status:** Accepted · 2026-06-19 · **Note 2026-07-15:** with ADR-0003 amended,
the default compose stack (and the OCI deploy, which enables no extra profiles)
runs searxng + api + ui; postgres/neo4j are opt-in `store`/`graph` profiles.

## Context
ARDEA's live profile runs a self-contained Docker Compose stack — postgres
(pgvector), neo4j, searxng, the FastAPI api, the ui, and optionally ollama for
self-hosted inference (`infra/docker-compose.yml`). We need a persistent host
for the demo and ongoing development that costs nothing at our current scale and
does not lock us into a managed-service bill we can't sustain pre-funding.

Oracle Cloud Infrastructure's **Always Free** tier offers Ampere A1 Compute:
up to **4 OCPUs and 24 GB RAM total**, spread across up to 2 ARM (aarch64)
instances, plus 200 GB block storage — with no time limit, unlike the 12-month
free credits other clouds give.

## Decision
Run the live stack on a single **OCI Ampere A1** instance (target shape:
`VM.Standard.A1.Flex`, 4 OCPU / 24 GB) under the Always Free tier. Treat OCI as
the default home for the demo + dev deployment until we outgrow the free
allocation.

## Rationale
- **Free at our scale, indefinitely.** The full stack fits comfortably in
  24 GB; ollama is the only memory-hungry component and is optional.
- **ARM is not a blocker.** Every image we run already publishes arm64:
  `pgvector/pgvector:pg16`, `neo4j:5.26-community`, `searxng/searxng`,
  `ollama/ollama`, and our own api/ui images build cleanly on aarch64.
- **No new coupling.** The stack stays plain Docker Compose, self-hostable per
  ADR 0003; OCI is just where we point it. Nothing in the app depends on Oracle.

## Consequences
- CI/CD and our local api/ui Dockerfiles must produce **arm64** images (or
  multi-arch) so what we test matches what OCI runs.
- OCI A1 capacity in popular regions is sometimes contended at provisioning
  time; pick a region with available A1 stock and reserve early.
- The free tier is the ceiling: scaling past 4 OCPU / 24 GB (e.g. a real pilot
  with a large partner) means paying OCI or moving — a deliberate, later
  decision, not a surprise. The Compose-only design keeps that move cheap.
- Two stores plus search and inference on one box share resources; if the demo
  needs headroom, split across the second Always-Free A1 instance.
