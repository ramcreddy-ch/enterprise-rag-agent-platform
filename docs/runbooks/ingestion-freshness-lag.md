# Runbook: Ingestion Freshness Lag

**SLO**: newly ingested or updated documents should be queryable within 15
minutes of the `/v1/ingest` request completing.

## Symptoms

- A document known to have been submitted for ingestion does not appear in
  query results after the freshness window.
- `IngestResponse.chunks_upserted` is 0 when a genuine content change was
  expected (check `chunks_unchanged` — if it's non-zero instead, the
  content-hash-based idempotency check believes nothing changed; see
  "Diagnosis" below).

## Diagnosis

1. Confirm the ingestion request actually completed successfully (check
   the `/v1/ingest` response status and `chunks_upserted` count).
2. If `chunks_unchanged` is unexpectedly high: the submitted `raw_text` is
   whitespace-normalized-identical to what's already indexed
   (`tools/ingestion.py::content_hash` normalizes whitespace and case). If
   only ACL scopes/tenant/sensitivity changed and content is identical,
   confirm you're running a version where `upsert_chunks` checks ACL
   metadata equality, not just content hash — see
   `tests/test_chunking.py::test_reingesting_with_only_an_acl_change_still_updates_the_index`.
3. Check `SearchClient.is_available()` (`/readyz`) — if OpenSearch was
   degraded during the ingestion window, writes may have failed or been
   queued/retried, extending the lag.
4. Check for chunking anomalies: an unusually large document produces many
   chunks (`tools/ingestion.py::chunk_text`, default 220 words/chunk with
   40-word overlap) — a very large document can take meaningfully longer
   to embed and upsert than the SLO assumes; this is a capacity/tuning
   question, not necessarily a bug.

## Mitigation

- Ingestion is idempotent — always safe to simply re-submit the same
  `/v1/ingest` request.
- If OpenSearch was the bottleneck, confirm cluster health before
  re-submitting a large batch, to avoid compounding the backlog.

## Prevention

- Batch ingestion jobs should track their own completion and alert on job
  duration, not rely solely on the freshness SLO being observed
  reactively.
- Document version bumps (`IngestDocumentInput.version`) should be part of
  the standard content-update process so ingestion history is traceable in
  `ChunkMetadata.version`, independent of content-hash changes.
