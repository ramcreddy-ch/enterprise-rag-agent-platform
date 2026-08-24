# ADR-0001: OpenSearch hybrid search over pgvector-only

## Status
Accepted

## Context

Sibling repos in this portfolio (`mlops-agentic-platform`,
`llmops-inference-agent`) use Postgres + pgvector for retrieval, since RAG
there is a supporting feature over a modest, relatively uniform corpus. In
this repo, RAG *is* the product, over a heterogeneous, ACL-tagged corpus
that is expected to grow into the hundreds of thousands of chunks across
many document types, with document-level and tenant-level filtering on
essentially every query.

## Decision

Use OpenSearch as the primary retrieval backend, with dense k-NN (HNSW)
search combined with native BM25 full-text search, rather than
pgvector-only.

## Rationale

- **Hybrid search is a first-class feature, not a bolt-on.** OpenSearch
  natively supports combining `knn` and `multi_match`/BM25 queries in a
  single request, with the filter/must/should clause structure this repo
  relies on for ACL enforcement (see ADR-0002). pgvector gives you ANN
  search; getting comparably tuned BM25 alongside it means either a
  separate full-text index (Postgres `tsvector`) merged application-side,
  or bolting a second system on regardless — at which point you have two
  systems to operate either way.
- **Filtered ANN at scale.** Every query here carries a mandatory ACL
  filter. OpenSearch's `bool.filter` context is designed for exactly this:
  filter-context clauses are evaluated (and cached) before scoring, and
  apply to the k-NN portion of the query as well via filtered k-NN, so
  "search only within documents this caller can see" doesn't degrade into
  "search everything, then throw away most of the top-k" as filtered ANN
  can in some pgvector/HNSW configurations without native pre-filtering
  support.
- **Operational maturity for document-heavy workloads.** OpenSearch's
  index lifecycle management, sharding, and full-text tooling (highlighting,
  synonym support, custom analyzers) are relevant to a document corpus with
  varied structure (contracts, runbooks, tickets) in a way they are not for
  the more uniform embeddings-plus-metadata tables in the sibling repos.

## Consequences

- One more stateful system to operate (an OpenSearch domain) beyond
  Postgres, versus the sibling repos' single-datastore-for-everything
  design. Justified here because retrieval quality *is* the product.
- Postgres is still used, but scoped to what it's good at in this repo:
  the LangGraph checkpointer (conversation state) and the audit log — see
  ADR-0004-equivalent discussion in ARCHITECTURE.md's "Memory model".
- The `SearchClient` Protocol (`tools/search_client.py`) keeps this
  decision swappable in principle — a `PgVectorSearchClient` could
  implement the same interface — but the ACL-filter-in-query-DSL and
  hybrid-scoring design is written against OpenSearch's query model
  specifically, so swapping backends is not a drop-in exercise.
