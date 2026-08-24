"""Retrieval Agent: hybrid (dense + BM25) search per sub-query, ACL-filtered
at the search-backend query level (see security.acl and tools.search_client
module docstrings), merged/deduped across sub-queries, and re-ranked.

Degrade-not-fail: if the search backend reports the dense/embedding path
unavailable, we retry the same query with dense_weight=0.0, i.e. BM25-only
keyword search over the same ACL-filtered candidate set, rather than
failing the request outright. This is a deliberate availability tradeoff
(see docs/adr and docs/incidents/2026-05-embedding-service-outage) — a
degraded but still ACL-correct answer beats a hard failure for a knowledge
Q&A workload.
"""

from __future__ import annotations

import logging

from enterprise_rag.agents.state import RagState, hit_to_dict
from enterprise_rag.observability import metrics
from enterprise_rag.observability.tracing import stage_span
from enterprise_rag.security.acl import AccessContext
from enterprise_rag.tools.cache import QueryCache, build_cache_key
from enterprise_rag.tools.embeddings import EmbeddingClient
from enterprise_rag.tools.models import SearchHit
from enterprise_rag.tools.search_client import SearchClient

logger = logging.getLogger(__name__)

RERANK_EXACT_PHRASE_BONUS = 0.15
TOP_K_PER_SUBQUERY = 8
FINAL_TOP_K = 6


def _rerank(query_text: str, hits: list[SearchHit]) -> list[SearchHit]:
    """Lightweight cross-check re-ranker: boosts hits whose text contains an
    exact (case-insensitive) substring match for the query, on top of the
    combined dense+BM25 score. A production system would swap this for a
    cross-encoder; the interface (list[SearchHit] -> list[SearchHit]) is
    what would change, not the call site.
    """
    query_lower = query_text.lower()
    reranked = []
    for hit in hits:
        bonus = RERANK_EXACT_PHRASE_BONUS if query_lower in hit.chunk.text.lower() else 0.0
        reranked.append(hit.model_copy(update={"rerank_score": hit.combined_score + bonus}))
    reranked.sort(key=lambda h: h.rerank_score or 0.0, reverse=True)
    return reranked


def retrieve_node_factory(search_client: SearchClient, embedding_client: EmbeddingClient, cache: QueryCache, cache_ttl_seconds: int, cache_enabled: bool):
    def retrieve_node(state: RagState) -> dict:
        ctx = AccessContext.build(state["user_id"], state["scopes"], state.get("tenant_id", "internal"))
        sub_queries = state.get("sub_queries") or [state["original_query"]]

        degraded = not search_client.is_available()
        dense_weight = 0.0 if degraded else 0.6

        merged: dict[str, SearchHit] = {}
        total_candidates = 0

        with stage_span("query.retrieve", conversation_id=state.get("conversation_id", ""), degraded=degraded):
            for sub_query in sub_queries:
                cache_key = build_cache_key("retrieval", sub_query, ctx) if cache_enabled else None
                cached = cache.get(cache_key) if cache_key else None
                if cached:
                    metrics.CACHE_HIT_TOTAL.inc()
                else:
                    metrics.CACHE_MISS_TOTAL.inc()

                query_embedding = [] if degraded else embedding_client.embed(sub_query)
                result = search_client.hybrid_search(
                    sub_query, query_embedding, ctx, top_k=TOP_K_PER_SUBQUERY, dense_weight=dense_weight
                )
                total_candidates += result.total_candidates_after_acl_filter
                if cache_key and not cached:
                    cache.set(cache_key, "1", cache_ttl_seconds)

                for hit in result.hits:
                    existing = merged.get(hit.chunk.chunk_id)
                    if existing is None or hit.combined_score > existing.combined_score:
                        merged[hit.chunk.chunk_id] = hit

        reranked = _rerank(state["original_query"], list(merged.values()))[:FINAL_TOP_K]
        confidence = reranked[0].rerank_score if reranked and reranked[0].rerank_score is not None else 0.0

        return {
            "retrieved_hits": [hit_to_dict(h) for h in reranked],
            "total_candidates_after_acl_filter": total_candidates,
            "retrieval_confidence": round(confidence, 4),
            "retrieval_degraded": degraded,
            "route": "synthesize",
        }

    return retrieve_node
