"""Prometheus metrics. Registered once at import time; safe to import
multiple times in tests via the shared REGISTRY."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

QUERY_LATENCY_SECONDS = Histogram(
    "rag_query_latency_seconds",
    "End-to-end query latency (plan+retrieve+synthesize+verify)",
    buckets=(0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 30),
)

STAGE_LATENCY_SECONDS = Histogram(
    "rag_stage_latency_seconds",
    "Per-stage latency",
    labelnames=("stage",),
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8),
)

RETRIEVAL_PRECISION_PROXY = Histogram(
    "rag_retrieval_precision_proxy",
    "Fraction of retrieved chunks that end up cited in the final answer",
    buckets=(0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0),
)

HALLUCINATION_BLOCK_TOTAL = Counter(
    "rag_hallucination_block_total",
    "Answers blocked by the groundedness gate",
)

ACL_DENIAL_TOTAL = Counter(
    "rag_acl_denial_total",
    "Chunks excluded from a query's candidate set by ACL filtering",
)

CITATION_COVERAGE = Histogram(
    "rag_citation_coverage_ratio",
    "Fraction of synthesized answer sentences carrying a citation",
    buckets=(0.0, 0.25, 0.5, 0.75, 0.9, 1.0),
)

CACHE_HIT_TOTAL = Counter(
    "rag_cache_hit_total",
    "Query cache hits",
)

CACHE_MISS_TOTAL = Counter(
    "rag_cache_miss_total",
    "Query cache misses",
)

ESCALATION_TOTAL = Counter(
    "rag_escalation_total",
    "Queries escalated to a human reviewer",
    labelnames=("reason",),
)

EMBEDDING_COST_USD_TOTAL = Counter(
    "rag_embedding_cost_usd_total",
    "Cumulative estimated embedding cost in USD, from ingestion",
)

SEARCH_BACKEND_AVAILABLE = Gauge(
    "rag_search_backend_available",
    "1 if the search backend's dense/embedding path is available, 0 if degraded to BM25-only",
)
