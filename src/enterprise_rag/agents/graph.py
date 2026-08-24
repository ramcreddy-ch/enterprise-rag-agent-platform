"""LangGraph wiring: supervisor + 4 specialist agents.

    START -> plan -> retrieve -> [supervisor] -> synthesize -> verify -> [supervisor] -> END
                                       |                              |
                                       v                              v
                              escalate_out_of_scope           retry_synthesis (bounded)
                              escalate_sensitive                      |
                              escalate_low_confidence         escalate_groundedness
                                       |                              |
                                       v                              v
                                     END                             END

Every escalate_* node and the retry edge is a plain conditional edge driven
by agents/supervisor.py's pure routing functions — see that module's
docstring for why routing is rule-based rather than an extra LLM call.
"""

from __future__ import annotations

from dataclasses import dataclass

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from enterprise_rag.agents import supervisor
from enterprise_rag.agents.query_planning_agent import plan_node_factory
from enterprise_rag.agents.retrieval_agent import retrieve_node_factory
from enterprise_rag.agents.state import RagState
from enterprise_rag.agents.synthesis_agent import synthesize_node_factory
from enterprise_rag.agents.verification_agent import verify_node_factory
from enterprise_rag.config import Settings
from enterprise_rag.tools.cache import QueryCache
from enterprise_rag.tools.embeddings import EmbeddingClient
from enterprise_rag.tools.escalation import EscalationClient
from enterprise_rag.tools.llm_client import LLMClient
from enterprise_rag.tools.search_client import SearchClient


@dataclass
class GraphDependencies:
    llm_client: LLMClient
    search_client: SearchClient
    embedding_client: EmbeddingClient
    cache: QueryCache
    escalation_client: EscalationClient
    settings: Settings


def build_graph(deps: GraphDependencies, checkpointer: BaseCheckpointSaver):
    graph = StateGraph(RagState)

    graph.add_node("plan", plan_node_factory(deps.llm_client))
    graph.add_node(
        "retrieve",
        retrieve_node_factory(
            deps.search_client,
            deps.embedding_client,
            deps.cache,
            deps.settings.cache_ttl_seconds,
            deps.settings.cache_enabled,
        ),
    )
    graph.add_node("synthesize", synthesize_node_factory(deps.llm_client))
    graph.add_node("verify", verify_node_factory(deps.llm_client, deps.settings.groundedness_min_score))
    graph.add_node("accept", supervisor.accept_node)
    graph.add_node("escalate_out_of_scope", supervisor.escalate_node_factory(deps.escalation_client, "out_of_scope"))
    graph.add_node("escalate_sensitive", supervisor.escalate_node_factory(deps.escalation_client, "sensitive_topic"))
    graph.add_node("escalate_low_confidence", supervisor.escalate_node_factory(deps.escalation_client, "low_confidence"))
    graph.add_node("escalate_groundedness", supervisor.escalate_node_factory(deps.escalation_client, "groundedness_failure"))

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "retrieve")

    graph.add_conditional_edges(
        "retrieve",
        lambda s: supervisor.decide_after_retrieval(s, deps.settings.retrieval_confidence_min),
        {
            "synthesize": "synthesize",
            "escalate_out_of_scope": "escalate_out_of_scope",
            "escalate_sensitive": "escalate_sensitive",
            "escalate_low_confidence": "escalate_low_confidence",
        },
    )

    graph.add_edge("synthesize", "verify")

    graph.add_conditional_edges(
        "verify",
        lambda s: supervisor.decide_after_verification(s, deps.settings.max_synthesis_retries),
        {
            "accept": "accept",
            "retry_synthesis": "synthesize",
            "escalate_groundedness": "escalate_groundedness",
        },
    )

    graph.add_edge("accept", END)
    graph.add_edge("escalate_out_of_scope", END)
    graph.add_edge("escalate_sensitive", END)
    graph.add_edge("escalate_low_confidence", END)
    graph.add_edge("escalate_groundedness", END)

    return graph.compile(checkpointer=checkpointer)
