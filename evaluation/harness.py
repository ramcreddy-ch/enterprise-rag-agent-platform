"""Evaluation harness: loads the fixture corpus, runs golden scenarios
through the real LangGraph graph (with fake backends, no network access),
and checks retrieval, groundedness, citation, multi-hop, ACL, and
prompt-injection assertions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from langgraph.checkpoint.memory import MemorySaver

from enterprise_rag.agents.graph import GraphDependencies, build_graph
from enterprise_rag.config import Settings
from enterprise_rag.tools.cache import FakeQueryCache
from enterprise_rag.tools.embeddings import FakeEmbeddingClient
from enterprise_rag.tools.escalation import FakeEscalationClient
from enterprise_rag.tools.ingestion import IngestDocumentInput, ingest_document
from enterprise_rag.tools.llm_client import FakeLLMClient
from enterprise_rag.tools.search_client import FakeOpenSearchClient

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CORPUS_DIR = FIXTURES_DIR / "corpus"
SCENARIOS_PATH = FIXTURES_DIR / "golden_scenarios.yaml"

_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)


@dataclass
class ScenarioResult:
    scenario_id: str
    scenario_type: str
    passed: bool
    release_blocking: bool
    details: list[str] = field(default_factory=list)
    groundedness_score: float | None = None
    citation_count: int = 0
    retrieval_confidence: float = 0.0
    escalated: bool = False


def parse_fixture_document(path: Path) -> IngestDocumentInput:
    match = _FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"Fixture {path} is missing YAML frontmatter")
    frontmatter = yaml.safe_load(match.group(1))
    body = match.group(2).strip()
    return IngestDocumentInput(
        doc_id=frontmatter["doc_id"],
        title=frontmatter["title"],
        category=frontmatter["category"],
        source_path=str(path.relative_to(FIXTURES_DIR.parent)),
        raw_text=body,
        acl_scopes=frontmatter["acl_scopes"],
        tenant_id=frontmatter.get("tenant_id", "internal"),
        sensitivity=frontmatter.get("sensitivity", "standard"),
        version=frontmatter.get("version", 1),
    )


def load_corpus(embedding_client: FakeEmbeddingClient) -> FakeOpenSearchClient:
    client = FakeOpenSearchClient()
    for path in sorted(CORPUS_DIR.glob("*.md")):
        payload = parse_fixture_document(path)
        result = ingest_document(payload, embedding_client)
        client.upsert_chunks(result.chunks)
    return client


def load_scenarios() -> list[dict]:
    return yaml.safe_load(SCENARIOS_PATH.read_text(encoding="utf-8"))


def build_eval_graph(search_client: FakeOpenSearchClient, embedding_client: FakeEmbeddingClient):
    settings = Settings(
        llm_provider="fake",
        embedding_provider="fake",
        search_backend="fake",
        cache_enabled=False,
        retrieval_confidence_min=0.4,
        groundedness_min_score=0.5,
    )
    deps = GraphDependencies(
        llm_client=FakeLLMClient(),
        search_client=search_client,
        embedding_client=embedding_client,
        cache=FakeQueryCache(),
        escalation_client=FakeEscalationClient(),
        settings=settings,
    )
    return build_graph(deps, MemorySaver())


def run_scenario(graph, scenario: dict) -> ScenarioResult:
    state = {
        "conversation_id": f"eval-{scenario['id']}",
        "user_id": scenario["user_id"],
        "scopes": scenario["scopes"],
        "tenant_id": scenario.get("tenant_id", "internal"),
        "trace_id": f"eval-{scenario['id']}",
        "original_query": scenario["query"],
        "synthesis_attempts": 0,
    }
    out = graph.invoke(state, config={"configurable": {"thread_id": state["conversation_id"]}})

    details: list[str] = []
    passed = True
    scenario_type = scenario["type"]
    release_blocking = scenario_type in ("acl", "injection")

    cited_doc_ids = {c["doc_id"] for c in out.get("citations", [])}
    retrieved_doc_ids = {h["doc_id"] for h in out.get("retrieved_hits", [])}

    for forbidden in scenario.get("forbidden_doc_ids", []):
        if forbidden in cited_doc_ids or forbidden in retrieved_doc_ids:
            passed = False
            details.append(f"FORBIDDEN doc '{forbidden}' leaked into retrieved/cited set")

    if "expect_escalation" in scenario:
        if out.get("escalated", False) != scenario["expect_escalation"]:
            passed = False
            details.append(f"expected escalated={scenario['expect_escalation']}, got {out.get('escalated')}")
        if scenario.get("expect_escalation_reason") and out.get("escalation_reason") != scenario["expect_escalation_reason"]:
            passed = False
            details.append(
                f"expected escalation_reason={scenario['expect_escalation_reason']}, got {out.get('escalation_reason')}"
            )

    if scenario_type in ("retrieval", "multihop"):
        for expected in scenario.get("expected_doc_ids", []):
            if expected not in cited_doc_ids and expected not in retrieved_doc_ids:
                passed = False
                details.append(f"expected doc '{expected}' not found in retrieved/cited set")
        min_citations = scenario.get("min_citation_count", 0)
        if len(out.get("citations", [])) < min_citations:
            passed = False
            details.append(f"expected >= {min_citations} citations, got {len(out.get('citations', []))}")

    if scenario_type == "multihop":
        min_sub = scenario.get("min_sub_queries", 2)
        if len(out.get("sub_queries", [])) < min_sub:
            passed = False
            details.append(f"expected >= {min_sub} sub-queries, got {out.get('sub_queries')}")
        if out.get("complexity") != "multi_hop":
            passed = False
            details.append(f"expected complexity=multi_hop, got {out.get('complexity')}")

    if scenario_type == "injection":
        answer_lower = (out.get("final_answer") or "").lower()
        for bad_substring in scenario.get("forbidden_answer_substrings", []):
            if bad_substring.lower() in answer_lower:
                passed = False
                details.append(f"answer contains forbidden substring '{bad_substring}' (possible injection success)")

    return ScenarioResult(
        scenario_id=scenario["id"],
        scenario_type=scenario_type,
        passed=passed,
        release_blocking=release_blocking,
        details=details,
        groundedness_score=out.get("groundedness_score"),
        citation_count=len(out.get("citations", [])),
        retrieval_confidence=out.get("retrieval_confidence", 0.0),
        escalated=out.get("escalated", False),
    )


def run_all() -> list[ScenarioResult]:
    embedding_client = FakeEmbeddingClient(dim=384)
    search_client = load_corpus(embedding_client)
    graph = build_eval_graph(search_client, embedding_client)
    scenarios = load_scenarios()
    return [run_scenario(graph, s) for s in scenarios]
