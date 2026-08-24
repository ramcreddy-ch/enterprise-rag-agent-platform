"""Hybrid (dense + BM25) search client behind a Protocol.

ACL enforcement contract (see docs/adr/0002 and docs/THREAT_MODEL.md):
every implementation MUST restrict the candidate set to authorized chunks
*before* scoring/ranking, never filter the response after the fact. The
fake client below applies `acl_allows` as the very first step of
`hybrid_search`, and the real OpenSearch client bakes ACL scopes into the
`bool.filter` clause of the query DSL itself (filter clauses are applied by
OpenSearch before scoring, and score computation there has zero visibility
into non-matching documents). tests/test_search_client_acl_regression.py
pins this behavior for the fake client, which is what the graph and API
layers run against in CI.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from enterprise_rag.config import Settings
from enterprise_rag.security.acl import AccessContext, acl_allows, build_acl_filter_clauses
from enterprise_rag.tools.bm25 import Bm25Index
from enterprise_rag.tools.embeddings import cosine_similarity
from enterprise_rag.tools.models import Chunk, SearchHit, SearchResult

logger = logging.getLogger(__name__)

# Fixed BM25 raw-score divisor used to normalize into [0, 1] for combining
# with dense cosine similarity. Calibrated against typical chunk sizes in
# this corpus (~150-250 words); a real deployment should recalibrate against
# its own corpus rather than assume this constant transfers unchanged.
BM25_SCORE_SATURATION = 4.0


@dataclass
class UpsertResult:
    upserted_chunk_ids: list[str]
    unchanged_chunk_ids: list[str]


class SearchClient(Protocol):
    def upsert_chunks(self, chunks: list[Chunk]) -> UpsertResult: ...

    def hybrid_search(
        self,
        query_text: str,
        query_embedding: list[float],
        ctx: AccessContext,
        top_k: int = 10,
        dense_weight: float = 0.6,
    ) -> SearchResult: ...

    def is_available(self) -> bool: ...


class FakeOpenSearchClient:
    """In-memory stand-in for OpenSearch with realistic ACL-filtered hybrid
    search semantics, used in tests, local dev, and CI (no live cluster).
    """

    def __init__(self) -> None:
        self._chunks: dict[str, Chunk] = {}
        # doc_id -> chunk_index -> content_hash, for idempotent upsert
        self._hash_index: dict[tuple[str, int], str] = {}
        self._available = True

    def set_available(self, available: bool) -> None:
        """Test/demo hook for the degrade-not-fail fallback path."""
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def upsert_chunks(self, chunks: list[Chunk]) -> UpsertResult:
        upserted: list[str] = []
        unchanged: list[str] = []
        for chunk in chunks:
            key = (chunk.metadata.doc_id, chunk.metadata.chunk_index)
            existing_hash = self._hash_index.get(key)
            existing_chunk = self._chunks.get(chunk.chunk_id)
            # "Unchanged" requires both the content hash AND the ACL/tenant/
            # sensitivity metadata to match. Content-hash-only comparison
            # would silently skip an ACL correction pushed via re-ingestion
            # of a document whose text didn't change but whose access scope
            # did (see docs/THREAT_MODEL.md "ACL bypass, vector 4" and
            # docs/INTERVIEW_QA.md).
            acl_unchanged = existing_chunk is not None and (
                existing_chunk.acl_scopes == chunk.acl_scopes
                and existing_chunk.tenant_id == chunk.tenant_id
                and existing_chunk.sensitivity == chunk.sensitivity
            )
            if existing_hash == chunk.metadata.content_hash and existing_chunk is not None and acl_unchanged:
                unchanged.append(chunk.chunk_id)
                continue
            self._chunks[chunk.chunk_id] = chunk
            self._hash_index[key] = chunk.metadata.content_hash
            upserted.append(chunk.chunk_id)
        return UpsertResult(upserted_chunk_ids=upserted, unchanged_chunk_ids=unchanged)

    def hybrid_search(
        self,
        query_text: str,
        query_embedding: list[float],
        ctx: AccessContext,
        top_k: int = 10,
        dense_weight: float = 0.6,
    ) -> SearchResult:
        # --- Step 1: restrict candidates by ACL. Must happen before any
        # scoring/ranking touches the full corpus. ---
        candidates = [c for c in self._chunks.values() if acl_allows(c.acl(), ctx)]
        logger.info(
            "acl_filter_applied",
            extra={
                "user_id": ctx.user_id,
                "candidates_after_filter": len(candidates),
                "total_indexed": len(self._chunks),
            },
        )

        if not candidates:
            return SearchResult(hits=[], total_candidates_after_acl_filter=0, query_text=query_text)

        # --- Step 2: score only the authorized candidate set. ---
        bm25 = Bm25Index()
        bm25.index({c.chunk_id: c.text for c in candidates})

        bm25_scores = {c.chunk_id: bm25.score(query_text, c.chunk_id) for c in candidates}

        hits: list[SearchHit] = []
        for c in candidates:
            dense = cosine_similarity(query_embedding, c.embedding) if query_embedding else 0.0
            # Fixed-scale normalization (not "divide by the best score in
            # this candidate set"): normalizing by the in-set max would make
            # the top hit always land near 1.0 even when every candidate is
            # a poor match, which defeats confidence-based out-of-scope
            # detection (decide_after_retrieval in agents/supervisor.py).
            # BM25_SCORE_SATURATION is calibrated against this corpus so a
            # genuinely strong, multi-term match saturates near 1.0 while
            # incidental single-term overlap stays low. Mirrors the fixed
            # divisor used in OpenSearchHybridClient below, for consistent
            # behavior between the fake and real backends.
            bm25_norm = min(bm25_scores[c.chunk_id] / BM25_SCORE_SATURATION, 1.0)
            combined = dense_weight * dense + (1 - dense_weight) * bm25_norm
            hits.append(
                SearchHit(
                    chunk=c,
                    dense_score=dense,
                    bm25_score=bm25_norm,
                    combined_score=combined,
                )
            )

        hits.sort(key=lambda h: h.combined_score, reverse=True)
        return SearchResult(
            hits=hits[:top_k],
            total_candidates_after_acl_filter=len(candidates),
            query_text=query_text,
        )


class OpenSearchHybridClient:
    """Real OpenSearch-backed implementation.

    Requires opensearch-py and a live cluster; not exercised by unit tests.
    ACL scopes and tenant_id are indexed as keyword fields on every chunk
    document and are always supplied as `bool.filter` clauses (evaluated in
    the OpenSearch filter context, cached and unscored) — never as a
    post-search Python-side filter. Dense score comes from the k-NN plugin
    (HNSW), BM25 from OpenSearch's native `multi_match`; scores are combined
    client-side with the same weighting the fake client uses, so behavior is
    consistent across environments during local development.
    """

    def __init__(self, host: str, port: int, username: str, password: str, index: str, use_ssl: bool = True) -> None:
        from opensearchpy import OpenSearch

        self.index = index
        self.client = OpenSearch(
            hosts=[{"host": host, "port": port}],
            http_auth=(username, password),
            use_ssl=use_ssl,
            verify_certs=use_ssl,
        )

    def is_available(self) -> bool:
        try:
            return bool(self.client.ping())
        except Exception:  # noqa: BLE001 - availability probe, any error means unavailable
            return False

    def upsert_chunks(self, chunks: list[Chunk]) -> UpsertResult:
        from opensearchpy.helpers import bulk

        upserted: list[str] = []
        actions = []
        for c in chunks:
            actions.append(
                {
                    "_op_type": "update",
                    "_index": self.index,
                    "_id": c.chunk_id,
                    "doc": {
                        "text": c.text,
                        "embedding": c.embedding,
                        "acl_scopes": list(c.acl_scopes),
                        "tenant_id": c.tenant_id,
                        "sensitivity": c.sensitivity,
                        "doc_id": c.metadata.doc_id,
                        "title": c.metadata.title,
                        "category": c.metadata.category,
                        "source_path": c.metadata.source_path,
                        "version": c.metadata.version,
                        "content_hash": c.metadata.content_hash,
                        "chunk_index": c.metadata.chunk_index,
                    },
                    "doc_as_upsert": True,
                }
            )
            upserted.append(c.chunk_id)
        bulk(self.client, actions)
        return UpsertResult(upserted_chunk_ids=upserted, unchanged_chunk_ids=[])

    def hybrid_search(
        self,
        query_text: str,
        query_embedding: list[float],
        ctx: AccessContext,
        top_k: int = 10,
        dense_weight: float = 0.6,
    ) -> SearchResult:
        filter_clauses = build_acl_filter_clauses(ctx)

        body = {
            "size": top_k,
            "query": {
                "bool": {
                    # ACL enforced in the filter context: applied before
                    # scoring, not a post-processing step on the response.
                    "filter": filter_clauses,
                    "should": [
                        {"multi_match": {"query": query_text, "fields": ["text"], "boost": 1 - dense_weight}},
                    ],
                }
            },
        }
        response = self.client.search(index=self.index, body=body)
        hits: list[SearchHit] = []
        for raw in response.get("hits", {}).get("hits", []):
            src = raw["_source"]
            chunk = _chunk_from_source(raw["_id"], src)
            dense = cosine_similarity(query_embedding, src.get("embedding", [])) if query_embedding else 0.0
            bm25_norm = min(raw.get("_score", 0.0) / BM25_SCORE_SATURATION, 1.0)
            combined = dense_weight * dense + (1 - dense_weight) * bm25_norm
            hits.append(SearchHit(chunk=chunk, dense_score=dense, bm25_score=bm25_norm, combined_score=combined))
        hits.sort(key=lambda h: h.combined_score, reverse=True)
        return SearchResult(hits=hits, total_candidates_after_acl_filter=len(hits), query_text=query_text)


def _chunk_from_source(chunk_id: str, src: dict) -> Chunk:
    from enterprise_rag.tools.models import ChunkMetadata

    return Chunk(
        chunk_id=chunk_id,
        text=src["text"],
        embedding=src.get("embedding", []),
        acl_scopes=tuple(src.get("acl_scopes", [])),
        tenant_id=src.get("tenant_id", "internal"),
        sensitivity=src.get("sensitivity", "standard"),
        metadata=ChunkMetadata(
            doc_id=src["doc_id"],
            title=src["title"],
            category=src["category"],
            source_path=src["source_path"],
            version=src.get("version", 1),
            content_hash=src["content_hash"],
            chunk_index=src["chunk_index"],
        ),
    )


def build_search_client(settings: Settings) -> SearchClient:
    if settings.search_backend == "opensearch":
        return OpenSearchHybridClient(
            host=settings.opensearch_host,
            port=settings.opensearch_port,
            username=settings.opensearch_username,
            password=settings.opensearch_password,
            index=settings.opensearch_index,
            use_ssl=settings.opensearch_use_ssl,
        )
    return FakeOpenSearchClient()
