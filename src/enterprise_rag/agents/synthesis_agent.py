"""Synthesis Agent: generates an answer grounded strictly in the retrieved,
already-authorized chunks, with inline `[chunk_id]` citations. Retrieved
text is treated as untrusted data (see security.prompt_injection) — the
agent is never given raw tool/shell access, so a poisoned document can at
worst influence the wording of an answer that still has to pass the
Verification Agent's groundedness gate before it reaches the user.
"""

from __future__ import annotations

import logging

from enterprise_rag.agents.state import RagState, hits_from_state
from enterprise_rag.observability.tracing import stage_span
from enterprise_rag.security.prompt_injection import scan_for_injection
from enterprise_rag.tools.llm_client import ContextBlock, LLMClient

logger = logging.getLogger(__name__)


def synthesize_node_factory(llm_client: LLMClient):
    def synthesize_node(state: RagState) -> dict:
        hits = hits_from_state(state.get("retrieved_hits", []))
        context_blocks = [
            ContextBlock(chunk_id=h.chunk.chunk_id, doc_id=h.chunk.metadata.doc_id, title=h.chunk.metadata.title, text=h.chunk.text)
            for h in hits
        ]

        for block in context_blocks:
            scan = scan_for_injection(block.text)
            if scan.is_suspicious:
                logger.warning(
                    "prompt_injection_pattern_detected",
                    extra={"chunk_id": block.chunk_id, "patterns": scan.matched_patterns},
                )

        with stage_span("query.synthesize", conversation_id=state.get("conversation_id", "")):
            answer = llm_client.synthesize(state["original_query"], context_blocks)

        attempts = state.get("synthesis_attempts", 0) + 1
        return {"draft_answer": answer, "synthesis_attempts": attempts, "route": "verify"}

    return synthesize_node
