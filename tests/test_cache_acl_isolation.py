"""Cache keys must include ACL scope, or a cache hit becomes a cross-tenant
data leak (docs/incidents/2026-01-cache-key-cross-tenant-leak.md)."""

from __future__ import annotations

from enterprise_rag.security.acl import AccessContext
from enterprise_rag.tools.cache import FakeQueryCache, build_cache_key


def test_same_query_text_different_scopes_get_different_cache_keys():
    broad_ctx = AccessContext.build("alice", ["employee", "legal-team"])
    narrow_ctx = AccessContext.build("acme-user", ["customer-acme-corp"])

    key_broad = build_cache_key("retrieval", "what does the contract say", broad_ctx)
    key_narrow = build_cache_key("retrieval", "what does the contract say", narrow_ctx)

    assert key_broad != key_narrow


def test_cache_never_returns_a_hit_across_different_scopes():
    cache = FakeQueryCache()
    broad_ctx = AccessContext.build("alice", ["employee", "legal-team"])
    narrow_ctx = AccessContext.build("acme-user", ["customer-acme-corp"])

    key_broad = build_cache_key("retrieval", "acme contract terms", broad_ctx)
    cache.set(key_broad, "answer-grounded-in-restricted-contract-chunks", ttl_seconds=60)

    key_narrow = build_cache_key("retrieval", "acme contract terms", narrow_ctx)
    assert cache.get(key_narrow) is None


def test_same_scope_and_query_does_hit_cache():
    cache = FakeQueryCache()
    ctx = AccessContext.build("alice", ["employee"])
    key1 = build_cache_key("retrieval", "parental leave policy", ctx)
    cache.set(key1, "cached-answer", ttl_seconds=60)

    key2 = build_cache_key("retrieval", "Parental Leave Policy", ctx)  # case/whitespace normalized
    assert cache.get(key2) == "cached-answer"
