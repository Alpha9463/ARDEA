"""Storage adapters (StorePort).

* ``InMemoryStore`` — offline-safe default; holds documents/chunks for export and
  the Audit UI within a single run.
* The Postgres + pgvector source-of-truth and the Neo4j discovery-graph
  projection (plan §3.3) are added in roadmap step 6; this module is the seam.
"""

from __future__ import annotations

from ardea.domain.models import Chunk, Document


class InMemoryStore:
    """StorePort backed by process memory."""

    def __init__(self) -> None:
        self._documents: dict[str, Document] = {}
        self._chunks: dict[str, list[Chunk]] = {}

    def save_document(self, document: Document) -> None:
        self._documents[document.id] = document

    def save_chunks(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            self._chunks.setdefault(chunk.document_id, []).append(chunk)

    def get_document(self, document_id: str) -> Document | None:
        return self._documents.get(document_id)

    def documents(self) -> list[Document]:
        return list(self._documents.values())
