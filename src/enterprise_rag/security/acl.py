"""Access-control core.

This module is the single source of truth for "is a caller allowed to see
this chunk". Every retrieval path (fake client, real OpenSearch client,
cache layer) MUST call through `acl_allows` or `build_acl_filter_clauses` —
never re-implement the predicate inline. That is what lets us reason about
ACL correctness structurally instead of by convention: there is exactly one
place a bug can hide.

Threat model context (see docs/THREAT_MODEL.md): the dangerous failure mode
is *post-filtering* — running a similarity search over the full corpus and
only removing unauthorized hits afterwards. Post-filtering leaks in two
ways: (1) a top-k cutoff applied before filtering silently drops authorized
results in favor of unauthorized ones that scored higher, and worse,
(2) any code path that inspects the pre-filter result set (logging,
re-ranking, caching, "did you mean" suggestions) can observe unauthorized
content before it is removed. ACL predicates in this codebase are therefore
always applied as a *candidate-restriction* step before scoring/ranking,
mirroring how a real search engine applies `filter` clauses inside the
query DSL rather than filtering the response.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AccessContext:
    """Identity and authorization scopes for the caller of a query.

    `scopes` is the flat set of ACL scope strings the caller carries, e.g.
    {"employee"}, {"employee", "legal-team"}, or {"customer-acme-corp"} for
    an external customer-portal identity. A chunk is visible to a caller iff
    the chunk's `acl_scopes` intersects the caller's `scopes`.
    """

    user_id: str
    scopes: frozenset[str]
    tenant_id: str = "internal"

    @staticmethod
    def build(user_id: str, scopes: list[str], tenant_id: str = "internal") -> AccessContext:
        return AccessContext(user_id=user_id, scopes=frozenset(scopes), tenant_id=tenant_id)


@dataclass(frozen=True)
class ChunkACL:
    """The ACL metadata attached to every indexed chunk at ingestion time."""

    acl_scopes: frozenset[str]
    sensitivity: str = "standard"  # standard | sensitive
    tenant_id: str = "internal"

    @staticmethod
    def build(acl_scopes: list[str], sensitivity: str = "standard", tenant_id: str = "internal") -> ChunkACL:
        return ChunkACL(acl_scopes=frozenset(acl_scopes), sensitivity=sensitivity, tenant_id=tenant_id)


def acl_allows(chunk_acl: ChunkACL, ctx: AccessContext) -> bool:
    """The single authorization predicate used by every retrieval backend.

    Access is granted iff the chunk's acl_scopes and the caller's scopes
    intersect. Tenant isolation is expressed as just another scope
    (e.g. "customer-acme-corp"), so a customer identity with only that
    scope can never match an "internal"-only or "legal-team"-only chunk,
    and an internal employee without the tenant scope can never match a
    customer-restricted chunk either. There is no separate tenant carve-out
    that could be forgotten in one code path and not another.
    """
    return bool(chunk_acl.acl_scopes & ctx.scopes)


def build_acl_filter_clauses(ctx: AccessContext) -> list[dict]:
    """Build OpenSearch `filter` (not post-processing) clauses for a query.

    These clauses are placed inside the `bool.filter` array of the search
    request itself, so OpenSearch restricts the candidate set before
    scoring ever happens — the same invariant `acl_allows` enforces for the
    in-memory fake client. Returned as terms-query DSL fragments; callers
    embed them directly in the query body they send to OpenSearch.
    """
    return [{"terms": {"acl_scopes": sorted(ctx.scopes)}}]


def cache_key_scope_fragment(ctx: AccessContext) -> str:
    """Deterministic fragment identifying the caller's ACL scope, for use in
    cache keys. Two callers with different scopes must never collide on the
    same cache key even if they ask byte-identical questions — otherwise a
    cache hit becomes a cross-tenant/cross-role data leak (see
    docs/incidents/2026-01-cache-key-cross-tenant-leak.md and
    tests/test_cache_acl_isolation.py).
    """
    return "|".join(sorted(ctx.scopes)) or "no-scopes"


@dataclass(frozen=True)
class AuditRecord:
    """One row of the compliance audit log: who accessed what, when."""

    user_id: str
    scopes: tuple[str, ...]
    query_text: str
    accessed_chunk_ids: tuple[str, ...]
    denied_chunk_ids: tuple[str, ...]
    timestamp: str
    trace_id: str = ""
    extra: dict = field(default_factory=dict)
