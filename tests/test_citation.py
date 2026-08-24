from __future__ import annotations

from enterprise_rag.tools.citation import (
    build_citations,
    extract_cited_chunk_ids,
    format_citations_markdown,
)
from enterprise_rag.tools.models import Chunk, ChunkMetadata, SearchHit


def _hit(doc_id: str, chunk_index: int = 0) -> SearchHit:
    chunk = Chunk(
        chunk_id=f"{doc_id}::chunk-{chunk_index}::abcd1234",
        text="Some retrieved text.",
        embedding=[],
        acl_scopes=("employee",),
        metadata=ChunkMetadata(
            doc_id=doc_id,
            title=doc_id.replace("-", " ").title(),
            category="hr_policy",
            source_path=f"hr/{doc_id}.md",
            content_hash="abcd1234",
            chunk_index=chunk_index,
        ),
    )
    return SearchHit(chunk=chunk, dense_score=0.5, bm25_score=0.5, combined_score=0.5)


def test_extract_cited_chunk_ids_finds_all_markers():
    text = "Leave is 16 weeks [doc-a::chunk-0::abcd1234]. Approval needed [doc-b::chunk-1::deadbeef]."
    ids = extract_cited_chunk_ids(text)
    assert ids == ["doc-a::chunk-0::abcd1234", "doc-b::chunk-1::deadbeef"]


def test_build_citations_maps_valid_chunk_ids():
    hit = _hit("hr-parental-leave-policy")
    answer = f"Leave is 16 weeks [{hit.chunk.chunk_id}]."
    result = build_citations(answer, [hit])

    assert len(result.citations) == 1
    assert result.citations[0].doc_id == "hr-parental-leave-policy"
    assert result.has_spoofed_citations is False


def test_build_citations_flags_spoofed_chunk_id_not_in_retrieved_set():
    hit = _hit("hr-parental-leave-policy")
    spoofed_id = "legal-contract-acme-msa::chunk-0::00000000"
    answer = f"Per the contract [{spoofed_id}] you are entitled to a refund."
    result = build_citations(answer, [hit])  # spoofed_id was never retrieved for this query

    assert result.has_spoofed_citations is True
    assert spoofed_id in result.spoofed_chunk_ids
    assert result.citations == ()


def test_build_citations_deduplicates_repeated_citations():
    hit = _hit("hr-parental-leave-policy")
    answer = f"Fact one [{hit.chunk.chunk_id}]. Fact two [{hit.chunk.chunk_id}]."
    result = build_citations(answer, [hit])
    assert len(result.citations) == 1


def test_format_citations_markdown_empty():
    assert format_citations_markdown(()) == "No sources cited."
