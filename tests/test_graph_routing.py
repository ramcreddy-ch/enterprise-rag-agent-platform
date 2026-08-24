from __future__ import annotations

import pytest
from langgraph.checkpoint.memory import MemorySaver

from enterprise_rag.agents import supervisor
from enterprise_rag.agents.graph import GraphDependencies, build_graph
from enterprise_rag.config import Settings
from enterprise_rag.tools.cache import FakeQueryCache
from enterprise_rag.tools.escalation import FakeEscalationClient
from enterprise_rag.tools.llm_client import FakeLLMClient

# --- Pure supervisor routing-function unit tests ---


def test_decide_after_retrieval_escalates_when_no_hits():
    assert supervisor.decide_after_retrieval({"retrieved_hits": []}, confidence_min=0.4) == "escalate_out_of_scope"


def test_decide_after_retrieval_escalates_sensitive_legal_contract():
    state = {
        "retrieved_hits": [{"category": "legal_contract", "sensitivity": "sensitive"}],
        "retrieval_confidence": 0.9,
    }
    assert supervisor.decide_after_retrieval(state, confidence_min=0.4) == "escalate_sensitive"


def test_decide_after_retrieval_escalates_low_confidence():
    state = {"retrieved_hits": [{"category": "hr_policy", "sensitivity": "standard"}], "retrieval_confidence": 0.1}
    assert supervisor.decide_after_retrieval(state, confidence_min=0.4) == "escalate_low_confidence"


def test_decide_after_retrieval_routes_to_synthesize_when_confident():
    state = {"retrieved_hits": [{"category": "hr_policy", "sensitivity": "standard"}], "retrieval_confidence": 0.9}
    assert supervisor.decide_after_retrieval(state, confidence_min=0.4) == "synthesize"


def test_decide_after_verification_accepts_when_grounded():
    assert supervisor.decide_after_verification({"groundedness_passed": True}, max_retries=1) == "accept"


def test_decide_after_verification_retries_within_budget():
    state = {"groundedness_passed": False, "synthesis_attempts": 1}
    assert supervisor.decide_after_verification(state, max_retries=1) == "retry_synthesis"


def test_decide_after_verification_escalates_once_budget_exhausted():
    state = {"groundedness_passed": False, "synthesis_attempts": 2}
    assert supervisor.decide_after_verification(state, max_retries=1) == "escalate_groundedness"


# --- Full graph integration tests ---


@pytest.fixture
def graph(populated_search_client, embedding_client):
    settings = Settings(llm_provider="fake", embedding_provider="fake", search_backend="fake", cache_enabled=False)
    deps = GraphDependencies(
        llm_client=FakeLLMClient(),
        search_client=populated_search_client,
        embedding_client=embedding_client,
        cache=FakeQueryCache(),
        escalation_client=FakeEscalationClient(),
        settings=settings,
    )
    return build_graph(deps, MemorySaver()), deps


def _run(graph_and_deps, user_id, scopes, query, conversation_id="conv-1"):
    graph, _ = graph_and_deps
    state = {
        "conversation_id": conversation_id,
        "user_id": user_id,
        "scopes": scopes,
        "tenant_id": "internal",
        "trace_id": "trace-1",
        "original_query": query,
        "synthesis_attempts": 0,
    }
    return graph.invoke(state, config={"configurable": {"thread_id": conversation_id}})


def test_employee_gets_grounded_answer_for_hr_question(graph):
    out = _run(graph, "alice", ["employee"], "What is our parental leave policy?")
    assert out["escalated"] is False
    assert out["final_answer"]
    assert out["citations"]


def test_customer_query_with_no_authorized_hits_escalates_out_of_scope(graph):
    # globex has no chunks tagged with its scope anywhere in the fixture
    # corpus, so the ACL-filtered candidate set is empty for any query.
    out = _run(graph, "globex-user", ["customer-globex-inc"], "What is our parental leave policy?")
    assert out["escalated"] is True
    assert out["escalation_reason"] == "out_of_scope"


def test_legal_team_question_about_sensitive_contract_escalates_to_human(graph):
    out = _run(
        graph,
        "legal-carol",
        ["employee", "legal-team"],
        "What is the liability cap in the Acme Corp master services agreement?",
        conversation_id="conv-legal",
    )
    assert out["escalated"] is True
    assert out["escalation_reason"] == "sensitive_topic"


def test_multi_hop_query_is_decomposed(graph):
    out = _run(
        graph,
        "alice",
        ["employee"],
        "How do we roll back a canary deployment and who needs to approve it?",
        conversation_id="conv-multihop",
    )
    assert out["complexity"] == "multi_hop"
    assert len(out["sub_queries"]) >= 2
