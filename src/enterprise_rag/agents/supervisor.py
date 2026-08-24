"""Supervisor: routing/handoff logic between specialist agents.

This is deliberately plain Python functions returning route labels, wired
into LangGraph as conditional edges in agents/graph.py — there is no
separate "supervisor LLM call" deciding routing, because routing here is a
small number of well-understood business rules (confidence thresholds,
retry budget, sensitivity flags) that do not benefit from being
non-deterministic. Escalation is one of the routes it can pick.
"""

from __future__ import annotations

from enterprise_rag.agents.state import RagState
from enterprise_rag.observability import metrics
from enterprise_rag.tools.escalation import EscalationClient, EscalationReason, EscalationRequest

SENSITIVE_ESCALATION_CATEGORIES = {"legal_contract"}


def decide_after_retrieval(state: RagState, confidence_min: float) -> str:
    hits = state.get("retrieved_hits", [])
    if not hits:
        return "escalate_out_of_scope"

    top = hits[0]
    if top["category"] in SENSITIVE_ESCALATION_CATEGORIES and top["sensitivity"] == "sensitive":
        return "escalate_sensitive"

    if state.get("retrieval_confidence", 0.0) < confidence_min:
        return "escalate_low_confidence"

    return "synthesize"


def decide_after_verification(state: RagState, max_retries: int) -> str:
    if state.get("groundedness_passed"):
        return "accept"
    if state.get("synthesis_attempts", 0) <= max_retries:
        return "retry_synthesis"
    return "escalate_groundedness"


def accept_node(state: RagState) -> dict:
    return {
        "final_answer": state["draft_answer"],
        "escalated": False,
        "escalation_reason": "none",
        "ticket_id": None,
        "route": "done",
    }


_DEFLECTION_MESSAGES: dict[EscalationReason, str] = {
    "out_of_scope": (
        "I could not find any authorized documents covering this question. "
        "I've routed it to a human expert who will follow up."
    ),
    "sensitive_topic": (
        "This question touches a sensitive/legal topic that requires human review rather than "
        "an automated answer. I've routed it to the appropriate team."
    ),
    "low_confidence": (
        "I found some potentially related material but I'm not confident enough in it to answer "
        "reliably. I've routed this to a human expert."
    ),
    "groundedness_failure": (
        "I was unable to produce an answer I could fully verify against our source documents. "
        "I've routed this to a human expert rather than risk giving you an unsupported answer."
    ),
}


def escalate_node_factory(escalation_client: EscalationClient, reason: EscalationReason):
    """Each escalation route (out_of_scope / sensitive_topic /
    low_confidence / groundedness_failure) gets its own node instance bound
    to a fixed reason, rather than inferring the reason from state — this
    keeps the reason a compile-time-known constant tied to the graph edge
    that reached it, not something that can drift out of sync with state.
    """

    def escalate_node(state: RagState) -> dict:
        request = EscalationRequest(
            user_id=state["user_id"],
            query_text=state["original_query"],
            reason=reason,
            conversation_id=state.get("conversation_id", ""),
            candidate_answer=state.get("draft_answer"),
            retrieval_confidence=state.get("retrieval_confidence"),
        )
        ticket = escalation_client.create_ticket(request)
        metrics.ESCALATION_TOTAL.labels(reason=reason).inc()

        return {
            "final_answer": _DEFLECTION_MESSAGES[reason],
            "escalated": True,
            "escalation_reason": reason,
            "ticket_id": ticket.ticket_id,
            "route": "done",
        }

    return escalate_node
