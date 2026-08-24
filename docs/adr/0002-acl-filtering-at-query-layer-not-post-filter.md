# ADR-0002: ACL filtering must happen at the search-query layer, never as a post-filter

## Status
Accepted

## Context

Every retrieval in this system is scoped to a caller's ACL. There are two
places that scoping could be implemented: (a) inside the search query
itself, restricting the candidate set before scoring/ranking, or (b) after
the search returns, by discarding hits the caller isn't authorized for.

## Decision

ACL filtering happens exclusively inside the search query, as a
candidate-restriction step evaluated before scoring. Post-filtering the
response is treated as a defect, not a style choice, and is the specific
regression `tests/test_search_client_acl_regression.py` exists to prevent.

## Rationale

Post-filtering looks correct in a demo (the caller's final response is
clean) but has two failure modes that only show up at scale or under
review:

1. **Silent under-return.** If ranking runs over the unrestricted corpus
   and filtering happens on the resulting top-k, an authorized document
   that would have ranked #8 can be pushed out of a top-5 result by five
   unauthorized documents that scored higher — the caller doesn't get an
   "access denied", they just get fewer, or worse, results than they were
   entitled to, with no signal anything was withheld.
2. **The unfiltered result set is a liability the moment anything touches
   it before the filter does.** Logging the raw hits for debugging,
   feeding them to a re-ranker, writing them to a cache — any of these
   observes unauthorized content. A system built around "filter last" has
   to remember to filter at every single one of those touchpoints forever;
   a system built around "filter first" has nothing unauthorized to leak
   in the first place.

The second point is the one that actually drove this decision: it's not
about this system's current code, it's about every future code path
someone adds without re-deriving the ACL invariant from scratch. Filtering
inside the query means the unauthorized data structurally never enters
memory during a request.

## Implementation

- `security/acl.py::acl_allows` is the single predicate. Both
  `SearchClient` implementations call it (or its OpenSearch DSL
  equivalent, `build_acl_filter_clauses`) as literally the first
  operation in `hybrid_search`.
- Real OpenSearch: ACL scopes go into `bool.filter`, which OpenSearch
  evaluates in filter context (cached, unscored) before the `should`
  clauses that drive relevance scoring run.
- Fake client (used in all tests, CI, and local dev): `candidates = [c for
  c in self._chunks.values() if acl_allows(c.acl(), ctx)]` runs before
  `Bm25Index.index()` is even constructed — BM25 corpus statistics
  themselves are computed only over the authorized candidate set, so they
  can't leak term/document-frequency information about restricted
  documents either.

## Consequences

- Every new retrieval code path must accept an `AccessContext` and pass it
  through to `hybrid_search`; there is no "internal" or "system" query
  path that skips ACL, by design (including the MCP server).
- `tests/test_search_client_acl_regression.py` is marked
  `acl_regression` and is a required, release-blocking CI gate — a PR that
  breaks ACL filtering cannot merge, full stop.
