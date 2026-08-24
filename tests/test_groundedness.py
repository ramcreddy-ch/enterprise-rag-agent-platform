from __future__ import annotations

from enterprise_rag.tools.groundedness import evaluate_groundedness_gate
from enterprise_rag.tools.llm_client import ContextBlock, FakeLLMClient
from enterprise_rag.tools.models import Chunk, ChunkMetadata, SearchHit


def _hit(text: str, doc_id: str = "hr-parental-leave-policy") -> SearchHit:
    chunk = Chunk(
        chunk_id=f"{doc_id}::chunk-0::abcd1234",
        text=text,
        embedding=[],
        acl_scopes=("employee",),
        metadata=ChunkMetadata(
            doc_id=doc_id, title="Doc", category="hr_policy", source_path="x.md",
            content_hash="abcd1234", chunk_index=0,
        ),
    )
    return SearchHit(chunk=chunk, dense_score=0.5, bm25_score=0.5, combined_score=0.5)


def test_score_groundedness_high_for_supported_claim():
    llm = FakeLLMClient()
    hit = _hit("Employees get 16 weeks of paid parental leave after one year of employment.")
    answer = f"Employees get 16 weeks of paid parental leave. [{hit.chunk.chunk_id}]"
    context_block = ContextBlock(
        chunk_id=hit.chunk.chunk_id, doc_id=hit.chunk.metadata.doc_id, title=hit.chunk.metadata.title, text=hit.chunk.text
    )
    result = llm.score_groundedness(answer, [context_block])
    assert result.score >= 0.5


def test_evaluate_groundedness_gate_passes_for_well_supported_answer():
    llm = FakeLLMClient()
    hit = _hit("Employees get 16 weeks of paid parental leave after one year of employment.")
    answer = f"Employees get 16 weeks of paid parental leave. [{hit.chunk.chunk_id}]"

    gate = evaluate_groundedness_gate(llm, answer, [hit], min_score=0.5)
    assert gate.passed is True
    assert gate.citation_check.has_spoofed_citations is False


def test_evaluate_groundedness_gate_fails_on_unsupported_claim():
    llm = FakeLLMClient()
    hit = _hit("Employees get 16 weeks of paid parental leave after one year of employment.")
    answer = f"Employees get unlimited vacation and a company car. [{hit.chunk.chunk_id}]"

    gate = evaluate_groundedness_gate(llm, answer, [hit], min_score=0.5)
    assert gate.passed is False


def test_evaluate_groundedness_gate_fails_with_no_citations():
    llm = FakeLLMClient()
    hit = _hit("Employees get 16 weeks of paid parental leave after one year of employment.")
    answer = "Employees get 16 weeks of paid parental leave."  # no [chunk_id] marker

    gate = evaluate_groundedness_gate(llm, answer, [hit], min_score=0.1)
    assert gate.passed is False
    assert "no citations" in gate.reason.lower()


def test_evaluate_groundedness_gate_fails_on_spoofed_citation():
    llm = FakeLLMClient()
    hit = _hit("Employees get 16 weeks of paid parental leave after one year of employment.")
    spoofed = "legal-contract-acme-msa::chunk-0::deadbeef"
    answer = f"You are entitled to a refund. [{spoofed}]"

    gate = evaluate_groundedness_gate(llm, answer, [hit], min_score=0.0)
    assert gate.passed is False
    assert gate.citation_check.has_spoofed_citations is True
