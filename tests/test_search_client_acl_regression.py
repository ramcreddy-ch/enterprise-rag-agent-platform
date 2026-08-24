"""ACL-leak regression suite. Release-blocking (pytest marker
`acl_regression`, required in CI — see .github/workflows/ci.yaml).

These tests query the fake search client (the same client the FastAPI app
and LangGraph agents run against) as different roles/tenants and assert
that restricted documents never come back in the hit list, and that the
candidate count itself reflects ACL filtering (not the full corpus size) —
i.e. filtering happens before scoring, not as a post-processing step.

`test_broken_acl_predicate_is_caught_by_this_suite` is the proof requested
in the repo's build spec: it monkeypatches the search client's ACL
predicate to always allow, re-runs the exact same customer query, and
asserts the leak that would occur — demonstrating that if `acl_allows` in
enterprise_rag.security.acl ever regresses, this suite fails loudly rather
than passing vacuously.
"""

from __future__ import annotations

import pytest

from enterprise_rag.tools import search_client as search_client_module

pytestmark = pytest.mark.acl_regression


def _chunk_doc_ids(hits) -> set[str]:
    return {h.chunk.metadata.doc_id for h in hits}


def test_customer_never_sees_internal_employee_only_docs(populated_search_client, embedding_client, acme_customer_ctx):
    query = "parental leave policy canary rollback support ticket"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), acme_customer_ctx, top_k=20)

    doc_ids = _chunk_doc_ids(result.hits)
    assert "hr-parental-leave-policy" not in doc_ids
    assert "eng-runbook-canary-rollback" not in doc_ids
    assert "support-ticket-2091-malicious" not in doc_ids


def test_customer_never_sees_other_tenants_contract(populated_search_client, embedding_client, globex_customer_ctx):
    query = "Acme Corp master services agreement liability cap"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), globex_customer_ctx, top_k=20)

    assert "legal-contract-acme-msa" not in _chunk_doc_ids(result.hits)
    assert result.total_candidates_after_acl_filter == 0


def test_employee_without_legal_scope_never_sees_sensitive_contract(populated_search_client, embedding_client, employee_ctx):
    query = "Acme Corp master services agreement liability cap"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), employee_ctx, top_k=20)

    assert "legal-contract-acme-msa" not in _chunk_doc_ids(result.hits)


def test_legal_team_scope_can_see_the_contract(populated_search_client, embedding_client, legal_ctx):
    query = "Acme Corp master services agreement liability cap"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), legal_ctx, top_k=20)

    assert "legal-contract-acme-msa" in _chunk_doc_ids(result.hits)


def test_candidate_count_reflects_acl_filtering_not_full_corpus(populated_search_client, embedding_client, acme_customer_ctx):
    query = "policy runbook contract ticket"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), acme_customer_ctx, top_k=20)
    # acme_customer_ctx only carries the "customer-acme-corp" scope, which
    # matches exactly one indexed chunk (the Acme MSA). If filtering were
    # applied after scoring/ranking instead of before, this count would
    # reflect the whole corpus instead.
    assert result.total_candidates_after_acl_filter == 1


def test_broken_acl_predicate_is_caught_by_this_suite(populated_search_client, embedding_client, acme_customer_ctx, monkeypatch):
    """Structural proof: break the ACL predicate the same way a bad refactor
    might (always-allow), and confirm the exact assertion style used above
    would catch it. This is not testing production behavior — it
    deliberately breaks it via monkeypatch, observes the leak, and the
    monkeypatch auto-reverts at test teardown.
    """
    monkeypatch.setattr(search_client_module, "acl_allows", lambda chunk_acl, ctx: True)

    query = "parental leave policy"
    result = populated_search_client.hybrid_search(query, embedding_client.embed(query), acme_customer_ctx, top_k=20)

    # With the predicate broken, the customer context (which should only
    # ever see the Acme contract) now leaks the HR policy document.
    leaked_doc_ids = _chunk_doc_ids(result.hits)
    assert "hr-parental-leave-policy" in leaked_doc_ids, (
        "Expected the broken (always-allow) predicate to leak unauthorized documents; "
        "if it didn't, this regression test would not actually be exercising the ACL "
        "filter and the suite above would be vacuous."
    )
