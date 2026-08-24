"""Verification/Groundedness Agent: the hallucination gate. Checks the
synthesized answer against the retrieved chunks before it is allowed to
reach the user. See docs/adr/0003-dedicated-groundedness-agent.md for why
this is a separate agent/gate rather than trusting the synthesis prompt.
"""

from __future__ import annotations

from enterprise_rag.agents.state import RagState, hits_from_state
from enterprise_rag.observability import metrics
from enterprise_rag.observability.tracing import stage_span
from enterprise_rag.tools.groundedness import evaluate_groundedness_gate
from enterprise_rag.tools.llm_client import LLMClient


def verify_node_factory(llm_client: LLMClient, min_score: float):
    def verify_node(state: RagState) -> dict:
        hits = hits_from_state(state.get("retrieved_hits", []))
        with stage_span("query.verify", conversation_id=state.get("conversation_id", "")):
            gate = evaluate_groundedness_gate(llm_client, state["draft_answer"], hits, min_score)

        if not gate.passed:
            metrics.HALLUCINATION_BLOCK_TOTAL.inc()

        citations = [
            {"chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title, "source_path": c.source_path}
            for c in gate.citation_check.citations
        ]
        coverage = len(citations) / max(len(hits), 1)
        metrics.CITATION_COVERAGE.observe(min(coverage, 1.0))

        return {
            "groundedness_score": gate.groundedness.score,
            "groundedness_passed": gate.passed,
            "unsupported_claims": list(gate.groundedness.unsupported_claims),
            "citations": citations,
            "route": "accept" if gate.passed else "retry_or_escalate",
        }

    return verify_node

