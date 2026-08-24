"""LangGraph state schema.

Kept as a JSON-safe TypedDict (plain str/int/float/bool/list/dict values
only) because the Postgres checkpointer serializes state on every
super-step; complex pydantic/dataclass objects are reconstructed on demand
from these plain fields via the `hits_from_state` helper rather than stored
directly, which keeps checkpointed state small, inspectable in `psql`, and
independent of any future change to the tool-layer models.

Short-term memory (this state, per conversation_id/thread_id) vs long-term
memory (the OpenSearch corpus, addressed fresh on every retrieve step) is
an explicit split — see docs/ARCHITECTURE.md "Memory model".
"""

from __future__ import annotations

from typing import Literal, TypedDict

from enterprise_rag.tools.models import Chunk, ChunkMetadata, SearchHit

EscalationReason = Literal["low_confidence", "out_of_scope", "sensitive_topic", "groundedness_failure", "none"]


class RetrievedHit(TypedDict):
    chunk_id: str
    doc_id: str
    title: str
    category: str
    source_path: str
    version: int
    content_hash: str
    chunk_index: int
    text: str
    acl_scopes: list[str]
    tenant_id: str
    sensitivity: str
    dense_score: float
    bm25_score: float
    combined_score: float
    rerank_score: float


class CitationRecord(TypedDict):
    chunk_id: str
    doc_id: str
    title: str
    source_path: str


class RagState(TypedDict, total=False):
    # Identity / session
    conversation_id: str
    user_id: str
    scopes: list[str]
    tenant_id: str
    trace_id: str

    # Query planning
    original_query: str
    complexity: str
    sub_queries: list[str]
    plan_reasoning: str

    # Retrieval
    retrieved_hits: list[RetrievedHit]
    total_candidates_after_acl_filter: int
    retrieval_confidence: float
    retrieval_degraded: bool  # true when we fell back to BM25-only

    # Synthesis
    draft_answer: str
    synthesis_attempts: int

    # Verification
    groundedness_score: float
    groundedness_passed: bool
    unsupported_claims: list[str]
    citations: list[CitationRecord]

    # Outcome
    final_answer: str | None
    escalated: bool
    escalation_reason: EscalationReason
    ticket_id: str | None
    route: str


def hit_to_dict(hit: SearchHit) -> RetrievedHit:
    return RetrievedHit(
        chunk_id=hit.chunk.chunk_id,
        doc_id=hit.chunk.metadata.doc_id,
        title=hit.chunk.metadata.title,
        category=hit.chunk.metadata.category,
        source_path=hit.chunk.metadata.source_path,
        version=hit.chunk.metadata.version,
        content_hash=hit.chunk.metadata.content_hash,
        chunk_index=hit.chunk.metadata.chunk_index,
        text=hit.chunk.text,
        acl_scopes=list(hit.chunk.acl_scopes),
        tenant_id=hit.chunk.tenant_id,
        sensitivity=hit.chunk.sensitivity,
        dense_score=hit.dense_score,
        bm25_score=hit.bm25_score,
        combined_score=hit.combined_score,
        rerank_score=hit.rerank_score if hit.rerank_score is not None else hit.combined_score,
    )


def hits_from_state(retrieved_hits: list[RetrievedHit]) -> list[SearchHit]:
    """Reconstruct typed SearchHit objects from checkpointed state, for
    tool-layer functions (citation building, groundedness scoring) that
    expect the richer model."""
    hits: list[SearchHit] = []
    for h in retrieved_hits:
        chunk = Chunk(
            chunk_id=h["chunk_id"],
            text=h["text"],
            embedding=[],
            acl_scopes=tuple(h["acl_scopes"]),
            tenant_id=h["tenant_id"],
            sensitivity=h["sensitivity"],
            metadata=ChunkMetadata(
                doc_id=h["doc_id"],
                title=h["title"],
                category=h["category"],
                source_path=h["source_path"],
                version=h["version"],
                content_hash=h["content_hash"],
                chunk_index=h["chunk_index"],
            ),
        )
        hits.append(
            SearchHit(
                chunk=chunk,
                dense_score=h["dense_score"],
                bm25_score=h["bm25_score"],
                combined_score=h["combined_score"],
                rerank_score=h.get("rerank_score"),
            )
        )
    return hits
