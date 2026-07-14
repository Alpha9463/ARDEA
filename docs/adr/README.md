# Architecture Decision Records

Short, dated records of the decisions that shaped ARDEA and *why*. New decisions
get the next number; superseded ones are marked, not deleted.

| # | Decision | Status |
|---|---|---|
| [0001](0001-language-python.md) | Python for the backend/pipeline | Accepted |
| [0002](0002-hexagonal-architecture.md) | Hexagonal (ports & adapters) | Accepted |
| [0003](0003-storage-postgres-neo4j.md) | Postgres source-of-truth + Neo4j discovery graph | Amended 2026-07-14 (Postgres deferred, Neo4j dormant) |
| [0004](0004-dual-indicator-taxonomy.md) | Dual indicator taxonomy, default to RDTII Guide | Accepted |
| [0005](0005-llm-strategy.md) | Anthropic-SDK adapter (Claude/DeepSeek) + OSS fallback | Amended 2026-07-14 (Gemini live default) |
| [0006](0006-citation-verification.md) | Architectural citation verification | Accepted |
| [0007](0007-hosting-oci-ampere-free-tier.md) | Host the live stack on OCI Ampere A1 (Always Free) | Accepted |
