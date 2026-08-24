"""POST /v1/ingest: document ingestion (chunk, embed, ACL-tag, idempotent
upsert)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from enterprise_rag.api.schemas import IngestRequest, IngestResponse
from enterprise_rag.tools.ingestion import IngestDocumentInput, ingest_document

router = APIRouter(prefix="/v1", tags=["ingestion"])


@router.post("/ingest", response_model=IngestResponse)
def ingest(payload: IngestRequest, request: Request) -> IngestResponse:
    embedding_client = request.app.state.embedding_client
    search_client = request.app.state.search_client

    result = ingest_document(IngestDocumentInput(**payload.model_dump()), embedding_client)
    upsert_result = search_client.upsert_chunks(result.chunks)

    return IngestResponse(
        doc_id=payload.doc_id,
        chunks_upserted=len(upsert_result.upserted_chunk_ids),
        chunks_unchanged=len(upsert_result.unchanged_chunk_ids),
        pii_redactions_applied=result.pii_redactions_applied,
    )
