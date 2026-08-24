"""Query/embedding cache. Cache keys ALWAYS include the caller's ACL scope
fragment (see security.acl.cache_key_scope_fragment) — without it, a cache
hit becomes a cross-tenant/cross-role data leak: caller A with broad access
populates the cache, caller B with narrower access asks the same question
text and gets A's (unauthorized-for-B) cached answer back. This is exactly
the failure mode in docs/incidents/2026-01-cache-key-cross-tenant-leak.md.
tests/test_cache_acl_isolation.py pins this behavior.
"""

from __future__ import annotations

import hashlib
from typing import Protocol

from enterprise_rag.config import Settings
from enterprise_rag.security.acl import AccessContext, cache_key_scope_fragment


def build_cache_key(namespace: str, query_text: str, ctx: AccessContext) -> str:
    scope_fragment = cache_key_scope_fragment(ctx)
    normalized_query = " ".join(query_text.lower().split())
    digest = hashlib.sha256(f"{normalized_query}|{scope_fragment}".encode()).hexdigest()[:24]
    return f"{namespace}:{digest}"


class QueryCache(Protocol):
    def get(self, key: str) -> str | None: ...

    def set(self, key: str, value: str, ttl_seconds: int) -> None: ...


class FakeQueryCache:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self._store.get(key)

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._store[key] = value


class RedisQueryCache:
    """Real Redis-backed cache. Not exercised in unit tests."""

    def __init__(self, redis_url: str) -> None:
        import redis

        self._client = redis.Redis.from_url(redis_url)

    def get(self, key: str) -> str | None:
        val = self._client.get(key)
        return val.decode("utf-8") if val is not None else None

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._client.set(key, value, ex=ttl_seconds)


def build_cache(settings: Settings) -> QueryCache:
    if not settings.cache_enabled:
        return FakeQueryCache()
    if settings.search_backend == "opensearch":  # proxy for "real infra configured"
        return RedisQueryCache(settings.redis_url)
    return FakeQueryCache()
