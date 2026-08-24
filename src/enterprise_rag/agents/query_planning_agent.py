"""Query Planning Agent: classifies complexity and decomposes multi-hop
questions into independently retrievable sub-queries.

Example: "how do we roll back a canary deployment and who needs to approve
it" decomposes into ["How do we roll back a canary deployment?", "Who needs
to approve a canary deployment rollback?"] so retrieval can hit the
engineering runbook and the approval-policy document independently instead
of hoping one hybrid query surfaces both.
"""

from __future__ import annotations

from enterprise_rag.agents.state import RagState
from enterprise_rag.observability.tracing import stage_span
from enterprise_rag.tools.llm_client import LLMClient


def plan_node_factory(llm_client: LLMClient):
    def plan_node(state: RagState) -> dict:
        query = state["original_query"]
        with stage_span("query.plan", conversation_id=state.get("conversation_id", "")):
            plan = llm_client.classify_query(query)
        return {
            "complexity": plan.complexity,
            "sub_queries": list(plan.sub_queries),
            "plan_reasoning": plan.reasoning,
            "route": "retrieve",
        }

    return plan_node
