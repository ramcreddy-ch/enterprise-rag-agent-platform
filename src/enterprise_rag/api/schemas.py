"""FastAPI request/response models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    user_id: str
    scopes: list[str] = Field(min_length=1, description="Caller's ACL scopes, e.g. ['employee'] or ['customer-acme-corp']")
    tenant_id: str = "internal"
    conversation_id: str
    query: str = Field(min_length=1, max_length=2000)


class CitationOut(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    source_path: str


class QueryResponse(BaseModel):
    conversation_id: str
    answer: str
    citations: list[CitationOut]
    escalated: bool
    escalation_reason: str
    ticket_id: str | None
    groundedness_score: float
    retrieval_confidence: float
    retrieval_degraded: bool
    complexity: str
    sub_queries: list[str]
    trace_id: str


class IngestRequest(BaseModel):
    doc_id: str
    title: str
    category: str
    source_path: str
    raw_text: str
    acl_scopes: list[str] = Field(min_length=1)
    tenant_id: str = "internal"
    sensitivity: str = "standard"
    version: int = 1


class IngestResponse(BaseModel):
    doc_id: str
    chunks_upserted: int
    chunks_unchanged: int
    pii_redactions_applied: int


class EscalationOut(BaseModel):
    ticket_id: str
    status: str
    reason: str
    user_id: str
    query_text: str


class HealthResponse(BaseModel):
    status: str
    service: str
    search_backend_available: bool
