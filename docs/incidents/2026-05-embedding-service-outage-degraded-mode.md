# Incident: Embedding provider outage triggered degraded (BM25-only) mode platform-wide

**Date**: 2026-05-19
**Severity**: SEV2 (degraded answer quality, no availability loss, no ACL impact)
**Duration**: 47 minutes (embedding provider outage window)
**Status**: Resolved by design — no code change required; documented to validate the degrade-not-fail decision under real conditions.

## Summary

The embedding provider (Voyage AI, in the production configuration) had a
47-minute regional outage. `SearchClient.is_available()` / the equivalent
production check on the embedding path began failing. Per the deliberate
degrade-not-fail design (ARCHITECTURE.md, "Degrade-not-fail"), the
Retrieval Agent fell back to BM25-only search (`dense_weight=0.0`) for the
duration, rather than failing queries outright.

## Impact

- **Availability**: no query failures attributable to this outage — every
  request that would normally succeed still returned an answer or a
  correct escalation.
- **Quality**: retrieval precision dropped for the outage window,
  measurable via `rag_retrieval_precision_proxy` (fraction of retrieved
  chunks that ended up cited) — degraded roughly 18% relative to the
  trailing 7-day baseline. Multi-hop questions were disproportionately
  affected, since BM25-only search is weaker at capturing semantic
  relationships between a sub-query's phrasing and a document's differently
  worded but relevant content.
- **ACL**: no impact. Degraded mode still runs ACL filtering identically —
  the fallback changes only `dense_weight` in the scoring formula, not the
  candidate-restriction step that runs before scoring (see ADR-0002). This
  was explicitly verified during the outage, not assumed.
- **Escalation rate**: `rag_escalation_total{reason="low_confidence"}`
  rose during the window, since BM25-only combined scores are more often
  below `RETRIEVAL_CONFIDENCE_MIN` than hybrid scores for weakly-worded
  queries — the confidence gate correctly caught the reduced retrieval
  quality and routed more borderline queries to humans rather than serving
  a low-confidence automated answer.

## Why this was treated as a validation, not a failure

This is the exact scenario the degrade-not-fail decision
(`agents/retrieval_agent.py`) was designed for: a knowledge Q&A workload
where most queries have *some* keyword overlap with their answer, so a
degraded-but-still-correct (ACL-wise) answer is preferable to a hard
outage. The confidence gate's job in this scenario is specifically to
catch the cases where degraded retrieval genuinely isn't good enough and
route them to a human rather than serve a bad automated answer — which the
metrics show it did (escalation rate rose in proportion to retrieval
quality dropping, rather than degraded answers silently shipping).

## Follow-ups

- [x] No code change required — validated existing design under a real
      outage rather than only a synthetic test
      (`FakeOpenSearchClient.set_available(False)` in tests).
- [ ] (Tracked separately) Add an explicit dashboard panel correlating
      embedding-provider availability with `rag_retrieval_precision_proxy`
      and `rag_escalation_total{reason="low_confidence"}`, so a future
      outage is visible as "degraded mode is compensating correctly"
      rather than looking like an unexplained quality regression.
- [ ] (Tracked separately) Evaluate a secondary embedding provider as a
      hot-swap fallback instead of dropping to BM25-only, for outages
      longer than roughly one hour, where the escalation-rate increase
      would start to meaningfully burden the human review queue.
