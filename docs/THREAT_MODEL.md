# Threat Model (STRIDE)

Scope: the enterprise RAG agent platform — ingestion pipeline, hybrid
search backend, LangGraph agents, FastAPI surface, and MCP server. Assets:
the document corpus (with its ACL metadata), conversation state, the audit
log, and provider credentials.

## Spoofing

| Threat | Mitigation |
|---|---|
| A caller supplies a forged `user_id`/`scopes` to `/v1/query` to widen access | Out of scope for this repo's code (it accepts caller-asserted identity, matching sibling repos' convention); a real deployment terminates auth at an API gateway/OIDC layer that populates `AccessContext` from a verified token, never from a client-supplied field directly. Documented as a deployment prerequisite, not solved in-app. |
| MCP client impersonates a higher-privilege identity | The MCP surface requires the same explicit `user_id`/`scopes`/`tenant_id` arguments as the API — there is no implicit "trusted MCP caller" identity, so an MCP client can only ever request the access it explicitly asserts, same as the REST API. |

## Tampering

| Threat | Mitigation |
|---|---|
| A document's content is altered after ingestion without re-review | Content-hash-keyed idempotent upsert (`tools/ingestion.py::content_hash`) means any content change produces a new hash and a genuine re-index, not a silent overwrite; version numbers are tracked in `ChunkMetadata.version`. |
| An attacker with ingestion access sets `acl_scopes=["employee"]` on a document that should be tenant-restricted, to widen exposure | Ingestion access itself must be restricted (out of scope for app code — enforced via the `/v1/ingest` endpoint's own authz, deployment-specific); within the app, ACL scopes are set explicitly per-document at ingestion and never inferred, so there's no default-open path. |
| Citation spoofing — a synthesized answer cites a chunk_id never actually retrieved for that query | `tools/citation.py::build_citations` cross-checks every citation against the actual retrieved set; a mismatch fails the groundedness gate (`tools/groundedness.py`). |

## Repudiation

| Threat | Mitigation |
|---|---|
| A caller (or operator) denies having accessed a sensitive document | `persistence/audit_log.py` records every query with user_id, scopes, query text, and the exact chunk_ids cited in the response, retained in an append-only Postgres table in production. |

## Information Disclosure (the primary risk surface — see "ACL bypass" below)

| Threat | Mitigation |
|---|---|
| Post-filter ACL bypass | See "ACL bypass" section below — this is the dedicated deep-dive. |
| Cross-tenant leakage via the query/embedding cache | Cache keys always include the caller's ACL scope fragment (`tools/cache.py::build_cache_key`); pinned by `tests/test_cache_acl_isolation.py`. See `docs/incidents/2026-01-cache-key-cross-tenant-leak.md`. |
| Cross-tenant leakage via BM25 corpus statistics (term/doc frequency computed over the full corpus could reveal that a rare term exists in a document the caller can't see, via score side-channels) | `tools/bm25.py::Bm25Index.index` is built strictly from the ACL-filtered candidate set passed in, never the full corpus — term/document frequency statistics themselves cannot reflect documents outside the caller's authorized set. |
| A poisoned document tricks the Synthesis Agent into describing content from other tenants' documents | The Synthesis Agent only ever receives chunks the Retrieval Agent already ACL-filtered for this specific caller — there is nothing unauthorized in its context window to leak, regardless of what an injected instruction asks for. See SECURITY.md, "Defense against prompt injection". |
| Verbose error messages leak document titles/paths the caller isn't authorized to see | API error responses are generic (`HTTPException` with fixed messages); the `/v1/escalations` endpoint returns a 501 rather than internal ticketing details when not using the fake in-memory client. |
| Secrets (API keys, DB credentials) exposed in logs or error output | `config.py` never logs settings values; secrets are sourced from AWS Secrets Manager in production and `.env` (gitignored) locally, never committed. |

## Denial of Service

| Threat | Mitigation |
|---|---|
| A single caller floods `/v1/query` with expensive multi-hop queries | HPA (`infrastructure/helm/.../templates/hpa.yaml`) scales pod count; per-query token budget (`config.py`, see also cost-management notes) bounds LLM spend per request. Rate limiting itself is expected at the API gateway layer, not this app. |
| OpenSearch or the LLM provider becomes slow/unavailable | `tenacity`-based retries with backoff on production clients; circuit-breaker-style `is_available()` check drives the degrade-not-fail fallback to BM25-only search (see ARCHITECTURE.md, "Degrade-not-fail"). |
| A pathological document (huge, or adversarially repetitive) blows up ingestion cost/time | Chunking is bounded by `DEFAULT_CHUNK_WORDS`; a production deployment would additionally cap max document size at the `/v1/ingest` endpoint. |

## Elevation of Privilege

| Threat | Mitigation |
|---|---|
| A caller with `scopes=["employee"]` crafts a query to retrieve `legal_contract` chunks scoped to `legal-team` | Structurally impossible via the retrieval path — `acl_allows` requires scope intersection, and there is no query parameter that can add scopes to an `AccessContext` server-side; the API only ever builds `AccessContext` from the caller-asserted scopes on the request body, and there is no bypass parameter that overrides it. |
| The `escalate_sensitive` path leaks the sensitive document's content in the deflection message | Deflection messages (`agents/supervisor.py::_DEFLECTION_MESSAGES`) are fixed, generic strings — they never interpolate retrieved chunk text. |
| A compromised pod's IAM role is used to access unrelated AWS resources | IRSA scopes the pod's IAM role to exactly its own Secrets Manager entries and its own OpenSearch/RDS resources (`infrastructure/terraform/modules/iam/`), least-privilege. |

## ACL bypass

This is the single most important section of this document, because
ACL-correctness is this repo's core risk (see SECURITY.md).

**Vector 1 — post-filter bypass.** The classic mistake: run similarity
search over the entire corpus, rank, take top-k, *then* drop unauthorized
hits. This is dangerous for two independent reasons: (a) authorized
results can be silently pushed out of the top-k by higher-scoring
unauthorized results before filtering runs, and (b) any code that touches
the pre-filter result set (logging, re-ranking, a cache write) observes
unauthorized content. **Mitigation**: both `SearchClient` implementations
apply `acl_allows` / `bool.filter` as a candidate-restriction step *before*
scoring (`tools/search_client.py`) — see ARCHITECTURE.md for the full
reasoning. **Verification**:
`tests/test_search_client_acl_regression.py` is a release-blocking pytest
suite (marker `acl_regression`, required in `.github/workflows/ci.yaml`),
and includes a structural proof
(`test_broken_acl_predicate_is_caught_by_this_suite`) that monkeypatches
the ACL predicate to always-allow and confirms the suite catches the
resulting leak — demonstrating the suite is not vacuous.

**Vector 2 — cache-based bypass.** A cache keyed on query text alone lets
a broadly-scoped caller's cached answer leak to a narrowly-scoped caller
asking the same question. **Mitigation**: `build_cache_key` always folds
in the caller's scope fragment. **Verification**:
`tests/test_cache_acl_isolation.py`.

**Vector 3 — prompt-injection-driven bypass.** A malicious document tries
to get the Synthesis Agent to ignore retrieval results and answer from
general knowledge (potentially describing other tenants' content it was
trained on, or fabricating detail), or to explicitly ask it to "reveal
other tenants' data". **Mitigation**: structural — the Synthesis Agent's
context window contains only already-ACL-filtered chunks, so there is
nothing unauthorized to leak regardless of instruction compliance; plus
pattern-based detection/fencing (`security/prompt_injection.py`) and the
downstream groundedness gate, which blocks unsupported claims regardless
of their origin. **Verification**: `evaluation/fixtures/golden_scenarios.yaml`
scenario `injection-01-malicious-support-ticket` (release-blocking in the
eval harness) plus `evaluation/fixtures/corpus/support_ticket_2091_malicious.md`.

**Vector 4 — stale ACL after a document's access grant changes.** If a
document's `acl_scopes` are tightened after indexing (e.g. a contract that
should have been `legal-team`-only was mistakenly indexed as
`employee`-visible), the old, wider ACL persists until the document is
re-ingested with corrected scopes. **Mitigation**: re-ingestion is
idempotent and cheap (content-hash keyed), so a corrected ACL can be
pushed by re-running ingestion with the same content and new
`acl_scopes` — the upsert updates the ACL metadata on the existing chunk
rather than requiring a full reindex. This is a known operational gap
(there is no automatic re-scan trigger) discussed further in
`docs/INTERVIEW_QA.md`, "How would you handle a document whose ACL changes
after it's already been indexed?".
