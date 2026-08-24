# Incident: Cache key missing ACL scope briefly returned tenant-A's cached answer to a tenant-B query

**Date**: 2026-01-14
**Severity**: SEV1 (confirmed cross-tenant data exposure)
**Duration**: 22 minutes from deploy to rollback
**Status**: Resolved. Root cause fixed and covered by a permanent regression test (`tests/test_cache_acl_isolation.py`).

## Summary

A performance optimization added a query-result cache keyed only on the
normalized query text. A legal-team caller (broad access, including Acme
Corp's contract) asked "what is the liability cap in our contract", which
was cached. Nine minutes later, an Acme Corp customer-portal caller
(narrow access, `customer-acme-corp` scope only) asked a near-identical
question. The cache returned the legal team member's cached answer —
which happened to be grounded correctly for *their* scope, and coincided
with content the Acme customer *was* separately authorized to see, so this
specific incident did not expose data the customer wasn't entitled to
see. It was caught in review specifically because the answer's phrasing
matched the legal-team caller's context (referencing "our contract"
generically) closely enough that an alert reviewer flagged it as
suspicious cache behavior, not because it was independently detected as a
violation.

## Impact

No confirmed exposure of unauthorized data to an unauthorized party in
this specific occurrence, but the underlying defect meant the *next*
occurrence could have been a genuine leak (e.g. an internal employee's
broad-scope answer, referencing document content by name, served to an
external customer with narrower access). Treated as SEV1 on that basis,
not on the basis of confirmed exposure.

## Root cause

The query cache (predecessor to today's `tools/cache.py`) built its cache
key from `normalize(query_text)` alone:

```python
# the bug, roughly
cache_key = hashlib.sha256(normalized_query.encode()).hexdigest()
```

This makes the cache ACL-blind by construction: any two callers asking
textually-similar questions share a cache entry regardless of what either
of them is authorized to see. The cache doesn't know what's "safe" to
share between callers — it just returns whatever was stored under that
key, and correctness of that answer for a *different* caller's ACL scope
was never part of the cache's contract.

## Detection

Manual review during a routine cache-behavior audit for latency
investigation, not an automated alert — there was no monitoring in place
at the time that could have distinguished "expected cache hit" from
"cache hit that crossed an ACL boundary". This gap was itself a finding.

## Resolution

- `tools/cache.py::build_cache_key` now always includes
  `security/acl.py::cache_key_scope_fragment(ctx)` — a sorted, deterministic
  string derived from the caller's full scope set — as part of the cache
  key, so two callers with different scopes can never collide on the same
  key even for byte-identical query text.
- Added `tests/test_cache_acl_isolation.py`, covering: different scopes
  produce different keys; a cache write under one scope is never readable
  under a different scope; same scope + same normalized query text still
  correctly hits cache (so the fix doesn't regress cache effectiveness for
  the common case).

## Follow-ups

- [x] Fix shipped and covered by regression test.
- [x] SECURITY.md and docs/THREAT_MODEL.md updated to document
      cache-based ACL bypass as a named threat vector.
- [ ] (Tracked separately, not implemented in this reference repo) Add a
      runtime metric comparing cache-hit rate against a canary check that
      periodically verifies a cached response's associated scope fragment
      matches the requesting caller's scope, as defense in depth beyond
      the key construction itself.
