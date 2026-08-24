"""Document ingestion: chunking, ACL/tenant/version tagging, idempotent upsert.

Idempotency: each chunk's `content_hash` is `sha256(normalized_text)`. The
search client keys upsert on (doc_id, chunk_index) and skips writes when the
stored hash for that key already matches, so re-running ingestion on an
unchanged document is a cheap no-op and a changed document produces a new
version without duplicate chunks.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from pydantic import BaseModel, Field

from enterprise_rag.security.pii_redaction import redact
from enterprise_rag.tools.embeddings import EmbeddingClient
from enterprise_rag.tools.models import Chunk, ChunkMetadata

DEFAULT_CHUNK_WORDS = 220
DEFAULT_OVERLAP_WORDS = 40


def chunk_text(text: str, chunk_words: int = DEFAULT_CHUNK_WORDS, overlap_words: int = DEFAULT_OVERLAP_WORDS) -> list[str]:
    """Word-count-based sliding-window chunking with overlap.

    Word counts (rather than raw characters) keep chunk boundaries readable
    for both HR prose and structured runbook steps, and overlap preserves
    context for claims that straddle a chunk boundary so grounding checks
    downstream do not spuriously fail on split sentences.
    """
    if overlap_words >= chunk_words:
        raise ValueError("overlap_words must be smaller than chunk_words")
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    start = 0
    step = chunk_words - overlap_words
    while start < len(words):
        window = words[start : start + chunk_words]
        chunks.append(" ".join(window))
        if start + chunk_words >= len(words):
            break
        start += step
    return chunks


def content_hash(text: str) -> str:
    normalized = " ".join(text.split()).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]


class IngestDocumentInput(BaseModel):
    """Typed tool input for LangGraph/MCP wiring."""

    doc_id: str
    title: str
    category: str
    source_path: str
    raw_text: str
    acl_scopes: list[str] = Field(min_length=1)
    tenant_id: str = "internal"
    sensitivity: str = "standard"
    version: int = 1


@dataclass
class IngestionResult:
    chunks: list[Chunk]
    pii_redactions_applied: int


def ingest_document(payload: IngestDocumentInput, embedding_client: EmbeddingClient) -> IngestionResult:
    pieces = chunk_text(payload.raw_text)
    chunks: list[Chunk] = []
    redactions = 0

    for idx, piece in enumerate(pieces):
        redaction = redact(piece)
        if redaction.had_redactions:
            redactions += 1
        clean_text = redaction.text
        chash = content_hash(clean_text)
        chunk_id = f"{payload.doc_id}::chunk-{idx}::{chash[:8]}"
        embedding = embedding_client.embed(clean_text)
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                text=clean_text,
                embedding=embedding,
                acl_scopes=tuple(payload.acl_scopes),
                tenant_id=payload.tenant_id,
                sensitivity=payload.sensitivity,
                metadata=ChunkMetadata(
                    doc_id=payload.doc_id,
                    title=payload.title,
                    category=payload.category,
                    source_path=payload.source_path,
                    version=payload.version,
                    content_hash=chash,
                    chunk_index=idx,
                ),
            )
        )
    return IngestionResult(chunks=chunks, pii_redactions_applied=redactions)
