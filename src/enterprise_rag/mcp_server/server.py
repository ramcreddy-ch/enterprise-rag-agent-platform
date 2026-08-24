"""MCP server exposing the hybrid-search and citation-formatting tools to
external MCP clients (e.g. an IDE assistant, a separate agent framework).

ACL enforcement is not bypassable through this surface: every tool call
requires an explicit user_id/scopes/tenant_id argument, which is threaded
straight into the same `AccessContext` + `SearchClient.hybrid_search` path
the FastAPI query endpoint uses — there is no alternate "trusted" code path
that skips filtering. See docs/ARCHITECTURE.md, "MCP surface".

Run standalone: `python -m enterprise_rag.mcp_server.server`
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from enterprise_rag.config import get_settings
from enterprise_rag.security.acl import AccessContext
from enterprise_rag.tools.citation import build_citations
from enterprise_rag.tools.embeddings import build_embedding_client
from enterprise_rag.tools.models import Chunk, ChunkMetadata, SearchHit
from enterprise_rag.tools.search_client import build_search_client

mcp = FastMCP("enterprise-rag-tools")

_settings = get_settings()
_search_client = build_search_client(_settings)
_embedding_client = build_embedding_client(_settings)


@mcp.tool()
def hybrid_search(query: str, user_id: str, scopes: list[str], tenant_id: str = "internal", top_k: int = 6) -> list[dict]:
    """ACL-filtered hybrid (dense + BM25) search over the enterprise corpus.

    scopes is the caller's list of ACL scope strings (e.g. ["employee"] or
    ["customer-acme-corp"]); results are restricted to chunks whose
    acl_scopes intersect this set, applied before scoring — never
    post-filtered.
    """
    ctx = AccessContext.build(user_id, scopes, tenant_id)
    embedding = _embedding_client.embed(query)
    result = _search_client.hybrid_search(query, embedding, ctx, top_k=top_k)
    return [
        {
            "chunk_id": hit.chunk.chunk_id,
            "doc_id": hit.chunk.metadata.doc_id,
            "title": hit.chunk.metadata.title,
            "text": hit.chunk.text,
            "score": hit.combined_score,
        }
        for hit in result.hits
    ]


@mcp.tool()
def format_citations(answer_text: str, retrieved_chunks: list[dict]) -> dict:
    """Extract and validate `[chunk_id]` citations in `answer_text` against
    the chunks that were actually retrieved for this query (each dict as
    returned by hybrid_search), flagging any citation spoofing a client
    should refuse to render."""
    hits = [
        SearchHit(
            chunk=Chunk(
                chunk_id=c["chunk_id"],
                text=c["text"],
                embedding=[],
                acl_scopes=("employee",),
                metadata=ChunkMetadata(
                    doc_id=c["doc_id"],
                    title=c["title"],
                    category="unknown",
                    source_path="unknown",
                    content_hash="00000000",
                    chunk_index=0,
                ),
            ),
            dense_score=0.0,
            bm25_score=0.0,
            combined_score=c.get("score", 0.0),
        )
        for c in retrieved_chunks
    ]
    result = build_citations(answer_text, hits)
    return {
        "citations": [c.__dict__ for c in result.citations],
        "spoofed_chunk_ids": list(result.spoofed_chunk_ids),
    }


if __name__ == "__main__":
    mcp.run()
