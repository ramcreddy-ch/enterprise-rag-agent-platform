# On-Call Runbook

## Service level objectives

| SLO | Target | Metric |
|---|---|---|
| Query latency (p95) | < 4s end-to-end (plan+retrieve+synthesize+verify) | `rag_query_latency_seconds` histogram |
| Ingestion freshness lag | New/updated documents queryable within 15 minutes of ingestion request | ingestion pipeline duration + upsert confirmation |
| Hallucination false-block rate | < 5% of groundedness-gate blocks are false positives (a genuinely grounded answer incorrectly blocked) | sampled review of `rag_hallucination_block_total` events |
| ACL correctness | Zero unauthorized documents returned, ever | release-blocking CI gate (`tests/test_search_client_acl_regression.py`), not a runtime SLO — there is no acceptable non-zero rate |

## Alert: elevated p95 query latency

1. Check `rag_stage_latency_seconds` broken down by `stage` label to find
   which stage regressed (plan/retrieve/synthesize/verify).
2. If `retrieve` regressed: check OpenSearch cluster health
   (`GET _cluster/health`), and check `/readyz` — if `search_backend_available`
   is `false`, the service has already degraded to BM25-only (see
   "Degrade-not-fail" in ARCHITECTURE.md); this is expected-and-handled,
   not a page-worthy failure by itself, but the underlying OpenSearch
   incident should still be tracked.
3. If `synthesize`/`verify` regressed: check the LLM provider's status
   page and `rag_cache_hit_total` vs `rag_cache_miss_total` — a cache
   outage (Redis down) forces every query through a full LLM round trip.
4. Check HPA status (`kubectl get hpa`) — if pod count is maxed and CPU/mem
   is saturated, this is a capacity issue; raise `maxReplicas` temporarily
   and file a capacity-planning follow-up.

## Alert: hallucination-block rate spike (`rag_hallucination_block_total`)

1. This usually means either (a) the corpus has a gap for a class of
   questions users are actually asking, or (b) a bad ingestion pushed
   low-quality/garbled chunks that can't ground a coherent answer.
2. Check `rag_escalation_total{reason="groundedness_failure"}` for the
   affected time window and sample a few escalated tickets
   (`GET /v1/escalations`, dev/fake environments; production tickets live
   in the external queue configured via `ESCALATION_QUEUE`).
3. If it's a corpus gap: this is a content problem, route to the
   knowledge-base owning team, not a code incident.
4. If it's a bad ingestion: check the audit log / ingestion logs for the
   affected `doc_id`, and re-ingest with corrected content — idempotent
   upsert means this is safe to retry.

## Alert: ACL-denial rate anomaly (`rag_acl_denial_total`)

A *sudden drop* to near-zero is more concerning than a high rate — it can
mean ACL filtering silently stopped restricting anything (the failure mode
`tests/test_search_client_acl_regression.py` exists to prevent from ever
shipping, but defense in depth matters at runtime too).

1. Immediately check whether a recent deploy touched
   `security/acl.py`, `tools/search_client.py`, or `tools/cache.py`.
2. If yes: this is a **security incident, not a performance incident** —
   page the security on-call, consider rolling back the deploy
   immediately rather than investigating forward.
3. Cross-check a sample of recent queries in the audit log
   (`persistence/audit_log.py`) against the caller's asserted scopes and
   the chunk_ids actually returned, to confirm or rule out an active leak.

## Alert: ingestion freshness lag exceeded

1. Check the ingestion endpoint's request logs for errors/timeouts.
2. Check `SearchClient.is_available()` / `/readyz` — if OpenSearch is
   degraded, ingestion (which requires write access, unlike degraded-mode
   read/search) may be failing outright rather than degrading.
3. Ingestion is idempotent (content-hash keyed) — it is always safe to
   simply retry a failed or partial ingestion batch.

## Escalation queue backing up

`GET /v1/escalations` (dev/fake) or the external ticketing queue
(`ESCALATION_QUEUE`, production) growing faster than it's triaged usually
means either a corpus coverage gap (see hallucination-block guidance
above) or a confidence-threshold miscalibration
(`RETRIEVAL_CONFIDENCE_MIN`) that's too conservative for the current
corpus/embedding quality. Do not lower the threshold without checking
whether the *cause* is a genuine coverage gap that should be fixed by
adding documents instead.
