# Enterprise RAG Agent Platform

An agentic, ACL-enforced, citation-grounded knowledge Q&A platform over a
heterogeneous internal document corpus (HR policy, IT policy, engineering
runbooks/wikis, legal contracts, support tickets). Unlike a typical agent
demo where retrieval is a supporting tool, retrieval *is* the product here:
the central engineering problem is proving that a caller can never receive
an answer grounded in a document they are not authorized to see, while
still answering multi-hop questions with accurate, verifiable citations.

Repo 4 of a 10-repo staff-level agentic AI portfolio. Sibling repos
(`sre-incident-agent`, `mlops-agentic-platform`, `llmops-inference-agent`)
share conventions: FastAPI + LangGraph + Postgres checkpointer, Terraform/
Helm/ArgoCD, GitHub Actions CI/CD, Fake clients behind Protocol interfaces
for fully offline testing.

## Business problem

Enterprise knowledge is scattered across HR/IT policy docs, engineering
wikis and runbooks, legal contracts, and support tickets, each with
different, legitimate access restrictions. A useful internal Q&A agent has
to do three hard things simultaneously: retrieve across that heterogeneous
corpus, decompose multi-hop questions that span multiple documents, and
*never* let an authorization bug turn into a data leak — while still
telling the user, with citations, exactly which document backs each claim.

## Use cases

**1. Internal support agent (HR policy, citation-grounded)**
> Q: "What's our parental leave policy?"
> A: "Full-time employees get 16 weeks of paid parental leave after one
> year of continuous employment... [hr-parental-leave-policy::chunk-0]"

**2. Legal/contract Q&A with hard tenant isolation**
> Q (as an Acme Corp customer-portal user): "What's the liability cap in
> our contract?"
> A: Routed to a human reviewer — the platform treats legal-contract
> questions as sensitivity-gated even for an authorized reader, rather than
> giving automated legal interpretation. A Globex Inc user asking the same
> question about their own contract gets their own contract's terms; asking
> about *Acme's* contract returns nothing, ever — not "access denied", just
> no result, because Globex's ACL scope never intersects Acme's chunks.

**3. Multi-hop engineering knowledge**
> Q: "How do we roll back a canary deployment and who needs to approve it?"
> A: Decomposed into two sub-queries hitting the rollback runbook and the
> approval requirement independently, then synthesized into one answer
> citing both source documents.

**4. Confidence-gated escalation**
> Low retrieval confidence, an empty authorized candidate set, or a
> sensitive-topic document (e.g. a legal contract) routes to a human
> reviewer instead of guessing. The Verification Agent also blocks any
> synthesized answer that isn't fully grounded in the retrieved,
> already-authorized chunks.

## Architecture at a glance

Supervisor + 4 specialist LangGraph agents: **Query Planning** (decompose
multi-hop questions) -> **Retrieval** (ACL-filtered hybrid dense+BM25
search against OpenSearch, re-ranked) -> **Synthesis** (answer strictly
grounded in retrieved+authorized chunks, inline `[chunk_id]` citations) ->
**Verification** (groundedness/hallucination gate; retries or escalates on
failure). Full diagram and ACL-enforcement design in
[ARCHITECTURE.md](ARCHITECTURE.md).

## Repository layout

```
src/enterprise_rag/    FastAPI app, LangGraph agents, tools, security, persistence, observability, MCP server
tests/                 pytest unit tests (ACL, chunking, groundedness, graph routing, cache isolation, citations)
evaluation/             12-15 golden scenario eval harness + 12-doc sample corpus fixtures
docs/                   ARCHITECTURE, SECURITY, THREAT_MODEL, ADRs, runbooks, incident reports, interview Q&A
infrastructure/        Terraform (EKS/OpenSearch/RDS/Secrets/IAM), Helm chart, ArgoCD Application, Grafana/Prometheus
.github/workflows/      CI (lint, typecheck, tests, ACL regression gate, eval, docker build) and CD
```

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate   # .venv\Scripts\activate on Windows
pip install -e ".[dev]"
cp .env.example .env      # defaults use fake/in-memory backends, no live infra needed

make lint typecheck test  # ruff, mypy, pytest (53 tests)
make eval                 # runs the 15 golden scenarios against the fake corpus
make run                  # starts the FastAPI app on :8080
```

By default every external dependency (OpenSearch, the LLM, embeddings,
Redis cache, the ticketing webhook) runs as a Fake/in-memory implementation
behind a `Protocol` interface — the entire test suite, evaluation harness,
and `make run` work with zero live infrastructure. Set the corresponding
`*_PROVIDER` / `*_BACKEND` env vars to point at real OpenSearch, Anthropic,
Voyage, Redis, and Postgres in a deployed environment.

## Example API call

```bash
curl -s localhost:8080/v1/query -X POST -H 'content-type: application/json' -d '{
  "user_id": "alice",
  "scopes": ["employee"],
  "conversation_id": "conv-1",
  "query": "What is our parental leave policy?"
}' | jq
```

## Key design decisions

See [docs/adr/](docs/adr/) for the full rationale; the two load-bearing
ones are ADR-0001 (OpenSearch hybrid search over pgvector-only) and
ADR-0002 (ACL filtering must happen inside the search query, never as a
post-processing step on the response — this is the property
`tests/test_search_client_acl_regression.py` pins and CI treats as
release-blocking).

## License

MIT.
