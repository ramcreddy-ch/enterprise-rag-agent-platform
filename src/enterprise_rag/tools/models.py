"""Shared domain models for chunks, documents, and search results."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from enterprise_rag.security.acl import ChunkACL


class ChunkMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    doc_id: str
    title: str
    category: str  # hr_policy | it_policy | engineering_runbook | legal_contract | support_ticket
    source_path: str
    version: int = 1
    content_hash: str
    chunk_index: int


class Chunk(BaseModel):
    """A single retrievable unit: text + dense embedding + ACL + metadata."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    chunk_id: str
    text: str
    embedding: list[float] = Field(default_factory=list)
    acl_scopes: tuple[str, ...]
    tenant_id: str = "internal"
    sensitivity: str = "standard"
    metadata: ChunkMetadata

    def acl(self) -> ChunkACL:
        return ChunkACL.build(list(self.acl_scopes), self.sensitivity, self.tenant_id)


class SearchHit(BaseModel):
    chunk: Chunk
    dense_score: float
    bm25_score: float
    combined_score: float
    rerank_score: float | None = None


class SearchResult(BaseModel):
    hits: list[SearchHit]
    total_candidates_after_acl_filter: int
    query_text: str
