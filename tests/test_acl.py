"""Unit tests for the core ACL predicate (enterprise_rag.security.acl).

This is the single most important correctness property in the repo: every
other ACL test (search client, cache, graph) is downstream of `acl_allows`
behaving correctly.
"""

from __future__ import annotations

from enterprise_rag.security.acl import (
    AccessContext,
    ChunkACL,
    acl_allows,
    build_acl_filter_clauses,
    cache_key_scope_fragment,
)


def test_matching_scope_is_allowed():
    ctx = AccessContext.build("alice", ["employee"])
    chunk_acl = ChunkACL.build(["employee"])
    assert acl_allows(chunk_acl, ctx) is True


def test_no_overlap_is_denied():
    ctx = AccessContext.build("bob", ["customer-acme-corp"])
    chunk_acl = ChunkACL.build(["employee"])
    assert acl_allows(chunk_acl, ctx) is False


def test_partial_scope_overlap_is_allowed():
    ctx = AccessContext.build("carol", ["employee", "legal-team"])
    chunk_acl = ChunkACL.build(["legal-team"])
    assert acl_allows(chunk_acl, ctx) is True


def test_tenant_scope_isolates_customers_from_each_other():
    acme_chunk = ChunkACL.build(["customer-acme-corp"], tenant_id="customer-acme-corp")
    globex_ctx = AccessContext.build("globex-user", ["customer-globex-inc"], "customer-globex-inc")
    assert acl_allows(acme_chunk, globex_ctx) is False


def test_tenant_scope_allows_the_matching_customer():
    acme_chunk = ChunkACL.build(["customer-acme-corp"], tenant_id="customer-acme-corp")
    acme_ctx = AccessContext.build("acme-user", ["customer-acme-corp"], "customer-acme-corp")
    assert acl_allows(acme_chunk, acme_ctx) is True


def test_internal_employee_cannot_see_customer_restricted_chunk_without_the_scope():
    acme_chunk = ChunkACL.build(["customer-acme-corp"], tenant_id="customer-acme-corp")
    employee_ctx = AccessContext.build("alice", ["employee"], "internal")
    assert acl_allows(acme_chunk, employee_ctx) is False


def test_empty_scopes_never_match_anything():
    ctx = AccessContext.build("nobody", [])
    chunk_acl = ChunkACL.build(["employee"])
    assert acl_allows(chunk_acl, ctx) is False


def test_build_acl_filter_clauses_reflects_caller_scopes():
    ctx = AccessContext.build("alice", ["employee", "legal-team"])
    clauses = build_acl_filter_clauses(ctx)
    assert clauses == [{"terms": {"acl_scopes": ["employee", "legal-team"]}}]


def test_cache_key_scope_fragment_differs_by_scope():
    a = AccessContext.build("alice", ["employee"])
    b = AccessContext.build("bob", ["customer-acme-corp"])
    assert cache_key_scope_fragment(a) != cache_key_scope_fragment(b)


def test_cache_key_scope_fragment_is_order_independent():
    a = AccessContext.build("alice", ["legal-team", "employee"])
    b = AccessContext.build("alice2", ["employee", "legal-team"])
    assert cache_key_scope_fragment(a) == cache_key_scope_fragment(b)
