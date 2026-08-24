"""POST /v1/query: the main agentic Q&A endpoint."""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Request

from enterprise_rag.api.schemas import CitationOut, QueryRequest, QueryResponse
from enterprise_rag.observability import metrics
from enterprise_rag.persistence.audit_log import make_audit_record

router = APIRouter(prefix="/v1", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def run_query(payload: QueryRequest, request: Request) -> QueryResponse:
    trace_id = uuid.uuid4().hex
    graph = request.app.state.graph
    audit_logger = request.app.state.audit_logger

    initial_state = {
        "conversation_id": payload.conversation_id,
        "user_id": payload.user_id,
        "scopes": payload.scopes,
        "tenant_id": payload.tenant_id,
        "trace_id": trace_id,
        "original_query": payload.query,
        "synthesis_attempts": 0,
    }
    config = {"configurable": {"thread_id": payload.conversation_id}}

    started = time.monotonic()
    result = graph.invoke(initial_state, config=config)
    metrics.QUERY_LATENCY_SECONDS.observe(time.monotonic() - started)

    accessed = [h["chunk_id"] for h in result.get("retrieved_hits", [])]
    audit_logger.record(
        make_audit_record(
            user_id=payload.user_id,
            scopes=frozenset(payload.scopes),
            query_text=payload.query,
            accessed_chunk_ids=[c["chunk_id"] for c in result.get("citations", [])],
            denied_chunk_ids=[],
            trace_id=trace_id,
        )
    )
    _ = accessed  # retained for future denied-set diffing against the pre-filter candidate count

    return QueryResponse(
        conversation_id=payload.conversation_id,
        answer=result.get("final_answer") or "",
        citations=[CitationOut(**c) for c in result.get("citations", [])],
        escalated=result.get("escalated", False),
        escalation_reason=result.get("escalation_reason", "none"),
        ticket_id=result.get("ticket_id"),
        groundedness_score=result.get("groundedness_score", 0.0),
        retrieval_confidence=result.get("retrieval_confidence", 0.0),
        retrieval_degraded=result.get("retrieval_degraded", False),
        complexity=result.get("complexity", "simple"),
        sub_queries=result.get("sub_queries", [payload.query]),
        trace_id=trace_id,
    )
