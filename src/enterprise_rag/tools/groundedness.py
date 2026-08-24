"""Groundedness/hallucination gate: the last check before an answer can
return to a user. See docs/adr/0003 for why this is a dedicated agent/tool
rather than trusting the synthesis prompt alone."""

from __future__ import annotations

from dataclasses import dataclass

from enterprise_rag.tools.citation import CitationCheckResult, build_citations
from enterprise_rag.tools.llm_client import ContextBlock, GroundednessResult, LLMClient
from enterprise_rag.tools.models import SearchHit


@dataclass(frozen=True)
class GroundednessGateResult:
    passed: bool
    groundedness: GroundednessResult
    citation_check: CitationCheckResult
    reason: str


def evaluate_groundedness_gate(
    llm_client: LLMClient,
    answer_text: str,
    authorized_hits: list[SearchHit],
    min_score: float,
) -> GroundednessGateResult:
    context_blocks = [
        ContextBlock(chunk_id=h.chunk.chunk_id, doc_id=h.chunk.metadata.doc_id, title=h.chunk.metadata.title, text=h.chunk.text)
        for h in authorized_hits
    ]
    groundedness = llm_client.score_groundedness(answer_text, context_blocks)
    citation_check = build_citations(answer_text, authorized_hits)

    if citation_check.has_spoofed_citations:
        return GroundednessGateResult(
            passed=False,
            groundedness=groundedness,
            citation_check=citation_check,
            reason=f"Spoofed citations referencing unretrieved chunks: {citation_check.spoofed_chunk_ids}",
        )

    if groundedness.score < min_score:
        return GroundednessGateResult(
            passed=False,
            groundedness=groundedness,
            citation_check=citation_check,
            reason=(
                f"Groundedness score {groundedness.score:.2f} below threshold {min_score:.2f}; "
                f"unsupported claims: {groundedness.unsupported_claims}"
            ),
        )

    if not citation_check.citations:
        return GroundednessGateResult(
            passed=False,
            groundedness=groundedness,
            citation_check=citation_check,
            reason="Answer contains no citations to authorized source chunks.",
        )

    return GroundednessGateResult(
        passed=True,
        groundedness=groundedness,
        citation_check=citation_check,
        reason="Groundedness and citation checks passed.",
    )
