# Architecture

## System diagram

```mermaid
flowchart TB
    subgraph Client
        U[Caller: user_id + ACL scopes + tenant_id]
    end

    subgraph API["FastAPI (src/enterprise_rag/api)"]
        Q[POST /v1/query]
        I[POST /v1/ingest]
        E[GET /v1/escalations]
        H[/healthz /readyz /metrics]
    end

    subgraph Graph["LangGraph supervisor + specialists (agents/graph.py)"]
        P[Query Planning Agent]
        R[Retrieval Agent]
        S[Synthesis Agent]
        V[Verification / Groundedness Agent]
        SUP[Supervisor routing rules]
        ESC[Escalate to human]
        ACC[Accept]
    end

    subgraph Tools["Tools (src/enterprise_rag/tools)"]
        SC[SearchClient: hybrid dense+BM25, ACL filter in query]
        EMB[EmbeddingClient]
        LLM[LLMClient]
        CACHE[QueryCache: ACL-scoped keys]
        GND[groundedness.py]
        CIT[citation.py]
        ING[ingestion.py: chunk + hash + ACL tag]
    end

    subgraph Backends
        OS[(OpenSearch: corpus, long-term memory)]
        PG[(Postgres: checkpointer + audit log)]
        REDIS[(Redis: query cache)]
        LLMAPI[[Anthropic Claude API]]
    end

    U --> Q
    Q --> P --> R --> SUP
    SUP -->|synthesize| S --> V --> SUP
    SUP -->|escalate_out_of_scope / escalate_sensitive / escalate_low_confidence / escalate_groundedness| ESC
    SUP -->|accept| ACC
    ACC --> Q
    ESC --> Q

    R --> SC --> OS
    R --> EMB
    R --> CACHE --> REDIS
    S --> LLM --> LLMAPI
    V --> GND --> LLM
    V --> CIT
    I --> ING --> EMB
    ING --> SC

    Graph <-.checkpoint per turn.-> PG
    Q -.audit record.-> PG
```

## Request lifecycle (one query)

1. **Plan** — the Query Planning Agent classifies the query as `simple` or
   `multi_hop` and, for multi-hop questions, decomposes it into independent
   sub-queries (e.g. "how do we roll back a canary deployment **and** who
   needs to approve it" -> two sub-queries, one per clause).
2. **Retrieve** — for each sub-query, the Retrieval Agent embeds the text,
   calls `SearchClient.hybrid_search` with the caller's `AccessContext`
   (user_id + ACL scopes + tenant_id), merges/dedupes hits across
   sub-queries, and re-ranks. If the embedding/dense path is unavailable,
   it degrades to BM25-only rather than failing (see ADR-0004 equivalent
   discussion in the retrieval agent docstring and
   `docs/incidents/2026-05-embedding-service-outage-degraded-mode.md`).
3. **Supervisor routes** on the retrieval outcome (`agents/supervisor.py`):
   - No authorized hits at all -> `escalate_out_of_scope`
   - Top hit is a `legal_contract` document flagged `sensitivity=sensitive`
     -> `escalate_sensitive` (even though the caller IS authorized — see
     ADR-0003's sibling reasoning: some topics get automated answers only
     when they're mundane, not just when they're authorized)
   - Retrieval confidence below threshold -> `escalate_low_confidence`
   - Otherwise -> `synthesize`
4. **Synthesize** — the Synthesis Agent generates an answer strictly from
   the retrieved (already-authorized) chunks, with inline `[chunk_id]`
   citations. Retrieved text is always chunk-fenced as untrusted data (see
   SECURITY.md) before it reaches a prompt.
5. **Verify** — the Verification/Groundedness Agent scores every claim in
   the draft answer against the retrieved chunks, and separately checks
   that every citation actually points at a chunk the caller retrieved for
   *this* query (citation-spoofing check). Below-threshold groundedness or
   any spoofed citation fails the gate.
6. **Supervisor routes again**: gate passed -> `accept`; gate failed and
   retry budget remains -> loop back to `synthesize`; retry budget
   exhausted -> `escalate_groundedness`.
7. The API layer writes an audit record (who, what query, which chunk_ids
   were actually returned/cited) and returns the response.

## ACL enforcement at retrieval time (the core design constraint)

**The rule: ACL filtering happens as a candidate-restriction step inside
the search query, before scoring/ranking — never as a post-processing step
on the response.** This is documented at the top of
`src/enterprise_rag/security/acl.py` and `src/enterprise_rag/tools/search_client.py`,
and it is the one property `tests/test_search_client_acl_regression.py`
exists to pin as a release-blocking CI gate.

Why post-filtering is the dangerous anti-pattern, not just an inefficiency:

- **Silent under-return.** If you rank the *entire* corpus and then drop
  unauthorized hits from the top-k, an authorized-but-lower-scoring
  document can be pushed out of the top-k by unauthorized documents that
  scored higher, before filtering ever runs. The caller gets *fewer*
  correct results with no indication anything was withheld.
- **Observability leakage.** Anything that inspects the pre-filter result
  set — logging, a re-ranker, a "did you mean" suggestion, a cache write —
  can observe unauthorized content before the filter step removes it.
  Post-filtering doesn't just risk leaking to the *caller*; it risks
  leaking to every downstream consumer of the unfiltered result.

Concretely, both search-client implementations enforce this the same way:

- `FakeOpenSearchClient.hybrid_search` (`tools/search_client.py`) computes
  `candidates = [c for c in self._chunks.values() if acl_allows(c.acl(), ctx)]`
  as literally the first line of the method, before BM25/dense scoring
  ever touches the data.
- `OpenSearchHybridClient.hybrid_search` places ACL scopes into the
  `bool.filter` clause of the OpenSearch query DSL (`build_acl_filter_clauses`),
  which OpenSearch evaluates before the `should`/scoring clauses run —
  filter-context queries are cached and unscored, and non-matching
  documents never enter the scoring phase at all.

`enterprise_rag.security.acl.acl_allows` is the single predicate both
implementations call — there is exactly one place a bug can hide, and
`tests/test_search_client_acl_regression.py::test_broken_acl_predicate_is_caught_by_this_suite`
demonstrates (by monkeypatching that exact predicate to always-allow) that
the regression suite actually detects a broken filter rather than passing
vacuously.

Tenant isolation is not a separate mechanism from role-based ACL — a
tenant is just another scope string (e.g. `"customer-acme-corp"`), checked
by the exact same `acl_allows` intersection test. This means there is no
second code path for "tenant check" that could independently drift out of
sync with the "role check".

## Multi-hop query decomposition

`agents/query_planning_agent.py` calls `LLMClient.classify_query`, which
returns a `QueryPlan(complexity, sub_queries, reasoning)`. The Retrieval
Agent then runs `hybrid_search` once per sub-query (each independently
ACL-filtered — decomposition never changes *what* a caller can see, only
how retrieval is shaped) and merges hits by `chunk_id`, keeping the
higher-scoring instance when a chunk is returned by more than one
sub-query. This lets a single question span multiple source documents
(e.g. a runbook for "how" and a policy doc for "who approves") without
requiring one query embedding to be simultaneously close to both.

## Memory model: short-term vs long-term

- **Short-term (conversation) memory**: LangGraph's Postgres checkpointer
  (`persistence/checkpointer.py`), keyed by `thread_id` = `conversation_id`.
  This is turn-by-turn graph state for one Q&A session — it survives pod
  restarts because it's persisted, but it is scoped to a single
  conversation and expires as any normal application state would.
- **Long-term memory**: the OpenSearch corpus index itself. There is no
  separate "memory" abstraction here — the enterprise document corpus,
  addressed fresh via `hybrid_search` on every retrieve step, *is* long-term
  memory, with ACL/tenant/version metadata attached at ingestion time
  (`tools/ingestion.py`). This split is deliberate: conversation state and
  the knowledge base have entirely different consistency, retention, and
  access-control requirements, and conflating them into one store would
  couple a per-user ephemeral concern to a shared, ACL-sensitive one.

## MCP surface

`src/enterprise_rag/mcp_server/server.py` exposes two tools over MCP:
`hybrid_search` and `format_citations`. ACL is not bypassable through this
surface — both tools require an explicit `user_id`/`scopes`/`tenant_id`
argument that feeds the same `AccessContext` + `SearchClient.hybrid_search`
path the FastAPI query endpoint uses. There is no "trusted" MCP-only code
path that skips filtering; an MCP client with narrow scopes gets exactly
the same restricted results a human user with those scopes would get
through the API.

## Degrade-not-fail

If `SearchClient.is_available()` reports the backend as unavailable (or, in
production, specifically the dense/embedding path), the Retrieval Agent
retries with `dense_weight=0.0` — i.e. BM25-only keyword search over the
same ACL-filtered candidate set — rather than failing the request. This is
a deliberate availability tradeoff: a degraded-but-still-ACL-correct answer
is better than a hard failure for a knowledge Q&A workload where most
queries have reasonable keyword overlap with their answer. See
`docs/incidents/2026-05-embedding-service-outage-degraded-mode.md`.

## Failure handling

- OpenSearch and LLM calls in the production clients use `tenacity` retries
  with exponential backoff (`tools/escalation.py`'s `HttpEscalationClient`
  is the concrete example; the same pattern applies to the production
  `OpenSearchHybridClient`/`AnthropicLLMClient` call sites).
- Ingestion is idempotent: each chunk's `content_hash` (sha256 of
  normalized text) is the upsert key, so re-running ingestion on an
  unchanged document is a no-op, and a changed document produces a new
  version without duplicate chunks (`tools/ingestion.py`,
  `tests/test_chunking.py::test_reingesting_unchanged_content_is_idempotent`).
- The groundedness gate has a bounded retry budget
  (`MAX_SYNTHESIS_RETRIES`, default 1) before escalating, so a
  stubbornly-ungrounded answer can never loop indefinitely.
