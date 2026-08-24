from __future__ import annotations

import pytest

from enterprise_rag.tools.embeddings import FakeEmbeddingClient
from enterprise_rag.tools.ingestion import (
    IngestDocumentInput,
    chunk_text,
    content_hash,
    ingest_document,
)


def test_chunk_text_respects_word_window_and_overlap():
    words = [f"word{i}" for i in range(500)]
    text = " ".join(words)
    chunks = chunk_text(text, chunk_words=100, overlap_words=20)

    assert len(chunks) > 1
    first_words = chunks[0].split()
    second_words = chunks[1].split()
    assert first_words[-20:] == second_words[:20]  # overlap preserved


def test_chunk_text_empty_input_returns_no_chunks():
    assert chunk_text("   ") == []


def test_chunk_text_rejects_overlap_ge_chunk_size():
    with pytest.raises(ValueError):
        chunk_text("a b c", chunk_words=10, overlap_words=10)


def test_content_hash_is_deterministic_and_whitespace_insensitive():
    a = content_hash("Hello   world")
    b = content_hash("hello world  ")
    assert a == b


def test_content_hash_changes_with_content():
    assert content_hash("policy A") != content_hash("policy B")


def test_ingest_document_tags_acl_and_version_metadata():
    client = FakeEmbeddingClient(dim=64)
    payload = IngestDocumentInput(
        doc_id="hr-remote-work-policy",
        title="Remote Work Policy",
        category="hr_policy",
        source_path="hr/remote_work.md",
        raw_text="Employees may work remotely up to three days per week with manager approval.",
        acl_scopes=["employee"],
        tenant_id="internal",
        version=2,
    )
    result = ingest_document(payload, client)

    assert len(result.chunks) == 1
    chunk = result.chunks[0]
    assert chunk.acl_scopes == ("employee",)
    assert chunk.metadata.version == 2
    assert chunk.metadata.chunk_index == 0
    assert len(chunk.embedding) == 64


def test_ingest_document_redacts_pii_before_storing():
    client = FakeEmbeddingClient(dim=32)
    payload = IngestDocumentInput(
        doc_id="support-ticket-9001",
        title="Support Ticket 9001",
        category="support_ticket",
        source_path="support/tickets/9001.md",
        raw_text="Please contact the customer at jane.doe@example.com or 555-123-4567 for follow-up.",
        acl_scopes=["employee"],
    )
    result = ingest_document(payload, client)

    assert result.pii_redactions_applied == 1
    text = result.chunks[0].text
    assert "jane.doe@example.com" not in text
    assert "REDACTED-EMAIL" in text


def test_reingesting_unchanged_content_is_idempotent():
    from enterprise_rag.tools.search_client import FakeOpenSearchClient

    client = FakeEmbeddingClient(dim=32)
    search = FakeOpenSearchClient()
    payload = IngestDocumentInput(
        doc_id="it-password-policy",
        title="Password Policy",
        category="it_policy",
        source_path="it/password_policy.md",
        raw_text="Passwords must be at least 14 characters and rotated every 180 days.",
        acl_scopes=["employee"],
    )
    first = ingest_document(payload, client)
    up1 = search.upsert_chunks(first.chunks)
    assert len(up1.upserted_chunk_ids) == 1
    assert len(up1.unchanged_chunk_ids) == 0

    second = ingest_document(payload, client)  # identical content re-ingested
    up2 = search.upsert_chunks(second.chunks)
    assert len(up2.upserted_chunk_ids) == 0
    assert len(up2.unchanged_chunk_ids) == 1


def test_reingesting_with_only_an_acl_change_still_updates_the_index():
    """Content-hash-only idempotency would silently skip an ACL correction
    pushed by re-ingesting a document whose text is unchanged but whose
    access scope was tightened or widened. See docs/THREAT_MODEL.md, ACL
    bypass vector 4."""
    from enterprise_rag.tools.search_client import FakeOpenSearchClient

    client = FakeEmbeddingClient(dim=32)
    search = FakeOpenSearchClient()
    base_kwargs = {
        "doc_id": "legal-contract-acme-msa",
        "title": "Acme MSA",
        "category": "legal_contract",
        "source_path": "legal/acme_msa.md",
        "raw_text": "Liability is capped at fees paid in the preceding twelve months.",
    }

    first = ingest_document(IngestDocumentInput(**base_kwargs, acl_scopes=["employee"]), client)
    search.upsert_chunks(first.chunks)

    corrected = ingest_document(IngestDocumentInput(**base_kwargs, acl_scopes=["legal-team", "customer-acme-corp"]), client)
    up = search.upsert_chunks(corrected.chunks)

    assert len(up.upserted_chunk_ids) == 1
    assert len(up.unchanged_chunk_ids) == 0
    stored = search._chunks[corrected.chunks[0].chunk_id]
    assert stored.acl_scopes == ("legal-team", "customer-acme-corp")
