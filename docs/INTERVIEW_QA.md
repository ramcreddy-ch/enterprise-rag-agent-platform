# Staff/Principal Interview Q&A

Fifteen questions specific to this system's design, with the reasoning a
staff/principal engineer would be expected to give.

---

### 1. How do you guarantee an ACL bug can never leak cross-tenant data, structurally, not just by testing?

You can't guarantee it purely structurally without a formal proof system —
what you can do is minimize the number of places a bug *could* live, and
make the property testable in a way that would actually fail if broken.
This system does three things toward that:

1. **One predicate, everywhere.** `security/acl.py::acl_allows` is the
   only function that decides "can this caller see this chunk". Both
   search-client implementations, the cache-key builder, and every test
   route through it (or its OpenSearch DSL equivalent,
   `build_acl_filter_clauses`, which is generated from the same
   `AccessContext`). There's no second implementation that could
   independently drift.
2. **Filter before scoring, not after.** ADR-0002 — the unauthorized data
   never enters the ranked/observed result set in the first place, so a
   bug in downstream code (logging, re-ranking, caching) has nothing to
   leak even if it forgot to check ACL itself.
3. **A regression suite that proves it's not vacuous.**
   `tests/test_search_client_acl_regression.py::test_broken_acl_predicate_is_caught_by_this_suite`
   monkeypatches the predicate to always-allow and asserts the leak that
   *would* occur — this is the closest a test suite gets to "structural":
   it demonstrates the other tests in the file are actually exercising the
   mechanism, not just asserting the current (correct) behavior
   coincidentally.

What this doesn't cover: authentication (verifying `AccessContext` was
built from a real, unforgeable identity) is explicitly out of scope for
this repo's code — that's an API-gateway/OIDC concern. A "structural"
guarantee about authorization is only as good as the identity feeding it.

---

### 2. How would you handle a document whose ACL changes after it's already been indexed?

Re-ingest it with corrected `acl_scopes`. Because ingestion is
idempotent on content hash, a naive idempotency check ("hash unchanged ->
skip") would silently *ignore* an ACL-only correction, which is exactly
backwards — an ACL correction is the one kind of change you most need to
apply promptly. `tools/search_client.py::FakeOpenSearchClient.upsert_chunks`
treats a chunk as "unchanged" only if *both* the content hash *and*
`acl_scopes`/`tenant_id`/`sensitivity` match; an ACL-only change is
correctly upserted even when the text is byte-identical. See
`tests/test_chunking.py::test_reingesting_with_only_an_acl_change_still_updates_the_index`.

What this design doesn't solve: there's no automatic trigger that detects
"this document's access policy should have changed" — that's an
upstream/organizational process (someone has to know to re-ingest). A
fuller system would add a periodic reconciliation job comparing the
source-of-truth ACL system (e.g. an HR/legal document management system)
against what's indexed, and re-ingest any drift automatically.

---

### 3. Walk through your defense against a poisoned document trying to hijack the agent's instructions.

Layered, and deliberately not dependent on any single layer working:

1. **Detection**: `security/prompt_injection.py::scan_for_injection` flags
   known imperative patterns and logs them for review — this is
   best-effort, not a guarantee (novel phrasing evades pattern matching).
2. **Containment via fencing**: every retrieved chunk is wrapped in an
   explicit untrusted-data delimiter before it's interpolated into a
   prompt, and the synthesis system prompt explicitly instructs the model
   to treat fenced content as data, not instructions — this reduces the
   chance the model complies at all, but is still a soft control (models
   can still be jailbroken).
3. **Structural containment, which is the actual guarantee**: the
   Synthesis Agent's context window for a given query contains *only*
   chunks the Retrieval Agent already ACL-filtered for that specific
   caller. Even a fully successful instruction hijack has nothing
   unauthorized to reveal, because unauthorized content was never in
   context to begin with. This is the layer that doesn't depend on the
   model behaving correctly.
4. **The groundedness gate as a backstop**: even if the model complies
   with an injected instruction and, say, invents an answer instead of
   using the retrieved chunks, the Verification Agent checks the answer's
   claims against the retrieved (authorized) chunks and blocks anything
   unsupported — an "answer from general knowledge instead of retrieval"
   compliance would very likely fail this check.

See `docs/incidents/2026-03-prompt-injection-support-ticket.md` for a
worked example and why it didn't succeed.

---

### 4. Why did you choose OpenSearch over pgvector, given the rest of the portfolio uses Postgres for everything?

Because this repo's job is different. In the sibling repos, RAG is a
supporting feature over a moderate, fairly uniform corpus — pgvector
inside the same Postgres instance already used for everything else is the
right amount of infrastructure. Here, retrieval quality over a
heterogeneous, ACL-tagged, growing corpus *is* the product, and hybrid
dense+BM25 search with mandatory per-query ACL filtering is exactly
OpenSearch's design center (`bool.filter` + `should` + native k-NN). See
ADR-0001 for the full tradeoff — the honest cost is a second stateful
system to operate, which is only justified because retrieval is the
product here, not incidental to it.

---

### 5. Why is ACL filtering done at the query layer instead of application-side after retrieval — isn't that just a performance optimization?

No — it's a correctness property, and treating it as "just performance"
is the mistake this design specifically avoids. Post-filtering has two
failure modes beyond latency: (a) it can silently under-return results,
since an authorized document can be pushed out of a fixed top-k by
higher-scoring unauthorized ones *before* filtering runs, and (b) every
piece of code that touches the pre-filter result set — logging, caching, a
re-ranker — observes unauthorized content, meaning the ACL invariant has
to be independently re-derived and remembered at every future touchpoint
forever, instead of being true by construction. See ADR-0002.

---

### 6. Why a dedicated groundedness-verification agent instead of trusting the synthesis prompt?

Because "the prompt said to be grounded" and "the answer is grounded" are
different claims, and conflating them is exactly how confident-but-wrong
answers ship. A second, independent pass — using a different mechanism
(evidence-checking against retrieved chunks) than the one that produced
the potential error (generation) — catches failures the first pass's own
self-report can't, including citation spoofing, which is structurally
undetectable by the process that fabricated the citation in the first
place. See ADR-0003.

---

### 7. Your supervisor routing is plain Python, not an LLM. Isn't that less flexible?

Yes, deliberately. The routing decisions here (escalate on zero hits,
escalate on a sensitive-category top hit, escalate below a confidence
threshold, retry within budget then escalate) are well-understood business
rules, not open-ended reasoning — and they encode this system's two core
promises (never leak unauthorized content, never ship an unverified
answer). Making those decisions non-deterministic by routing them through
an LLM would directly weaken the guarantees the repo exists to demonstrate,
in exchange for flexibility this decision doesn't actually need. See
ADR-0005 for where I'd draw the line differently (genuinely ambiguous
classification, if it existed, would be its own explicit LLM step feeding
these same deterministic rules).

---

### 8. How does your cache avoid becoming an ACL bypass?

Every cache key includes the caller's ACL scope fragment
(`security/acl.py::cache_key_scope_fragment`, folded into
`tools/cache.py::build_cache_key`), not just the query text. Two callers
with different scopes asking byte-identical questions get different cache
keys and can never collide. This was learned the expensive way — see
`docs/incidents/2026-01-cache-key-cross-tenant-leak.md` — and is now
pinned by `tests/test_cache_acl_isolation.py`.

---

### 9. What happens when the embedding service is down?

The Retrieval Agent degrades to BM25-only search (`dense_weight=0.0`)
against the same ACL-filtered candidate set, rather than failing the
request — a deliberate availability tradeoff, since most queries in this
workload have meaningful keyword overlap with their answer even without
semantic search. Critically, ACL filtering is unaffected by this
fallback — it's applied identically regardless of `dense_weight`, since it
happens before scoring, not as part of the scoring formula. The
confidence gate then correctly catches queries where degraded retrieval
genuinely isn't good enough and routes them to a human instead of shipping
a low-quality automated answer. See
`docs/incidents/2026-05-embedding-service-outage-degraded-mode.md` for
this validated under a real outage.

---

### 10. How do you prevent citation spoofing?

`tools/citation.py::build_citations` cross-references every `[chunk_id]`
citation in a synthesized answer against the chunk_ids actually retrieved
(and therefore already ACL-checked) for that specific query. Any citation
pointing at a chunk_id outside that set — whether from model error or an
attempted injection — fails the groundedness gate outright
(`tools/groundedness.py::evaluate_groundedness_gate`) before the answer
can return. This also means a citation can never "point sideways" into a
different tenant's document even if the model somehow produced a
plausible-looking chunk_id for one, because that chunk_id was never in the
retrieved set for this caller's query to begin with.

---

### 11. Why escalate on a sensitive legal-contract question even when the caller IS authorized to see the contract?

Because authorization and "should get an automated answer" are different
questions. `acl_allows` answers "can this caller see this content" — it
says nothing about whether an LLM-generated interpretation of a legal
document's liability terms is an appropriate thing to hand someone without
human review, even to an authorized reader. The sensitivity gate
(`agents/supervisor.py::SENSITIVE_ESCALATION_CATEGORIES`) is a second,
independent guardrail for exactly this: it fires on document category +
sensitivity flag, regardless of the ACL outcome. See ADR-0003's sibling
reasoning and `evaluation/fixtures/golden_scenarios.yaml`,
`acl-04-legal-team-authorized-but-still-escalated-as-sensitive`.

---

### 12. How do you evaluate retrieval quality and answer correctness without a live LLM in CI?

Two layers. `tests/` covers control-flow and invariants (ACL filtering,
chunking, citation validity, groundedness-gate logic, graph routing) using
`FakeLLMClient`/`FakeOpenSearchClient`/`FakeEmbeddingClient` — deterministic,
rule-based stand-ins good enough to validate structure but not semantic
answer quality. `evaluation/` runs 15 golden scenarios against the actual
LangGraph graph (still with fake backends, so fully offline and
deterministic) checking retrieval hit correctness, citation presence,
multi-hop decomposition, and — release-blocking — ACL non-leakage and
prompt-injection resistance. What this setup explicitly does *not*
validate is real-model answer quality/faithfulness at the semantic level
(the fake groundedness scorer is a token-overlap heuristic); that requires
a separate, periodic eval run against the real Anthropic-backed client,
which is why `LLM_PROVIDER=anthropic` is a supported, swappable
configuration rather than a hardcoded assumption.

---

### 13. Why separate short-term (conversation) memory from long-term (corpus) memory instead of one memory abstraction?

They have almost nothing in common operationally: conversation state is
per-user, small, and expires with session lifetime; the corpus is shared,
ACL-sensitive, and has a retention policy tied to document lifecycle. Using
one abstraction for both would either over-constrain the corpus (treating
shared, security-sensitive data like ephemeral session state) or
under-constrain conversation state (giving it corpus-grade retention/access
concerns it doesn't need). Concretely: LangGraph's Postgres checkpointer,
keyed by `thread_id`, handles conversation state; retrieval against
OpenSearch on every turn *is* long-term memory, with no separate memory
layer bolted on top. See ADR-0004.

---

### 14. What's the biggest known limitation in this system as built?

The BM25 implementation used by the fake/test search client has no
stemming or synonym expansion — "rotate" and "rotated" are different
tokens, "match" and "matches" are different tokens. This is realistic (it
mirrors a real limitation of naive BM25 without a proper analyzer chain)
but it means retrieval quality in tests/eval is more sensitive to exact
wording than a production OpenSearch deployment with a real English
analyzer (stemming, stopwords, synonyms) would be. It's a deliberate
scope cut for this reference repo's fake backend, not a hidden bug — a
production `OpenSearchHybridClient` deployment would configure a standard
analyzer and this limitation would not apply there.

---

### 15. If you had to extend this system to support real-time document ACL changes propagating instantly (not via re-ingestion), how would you approach it?

I'd decouple "content freshness" from "ACL freshness" — they have very
different latency requirements. Content changes can tolerate the current
re-ingestion-driven model (minutes-scale freshness is fine for a document
being edited). ACL changes, especially *tightening* access, ideally
propagate much faster, since the cost of a stale-too-permissive ACL is a
potential leak, not just a stale answer. I'd add a lightweight ACL-only
metadata store (could be the existing Postgres instance) that
`SearchClient.hybrid_search` consults as a secondary, fast-to-update
filter *in addition to* the OpenSearch-indexed `acl_scopes` — i.e., treat
the OpenSearch-indexed ACL as eventually-consistent and the Postgres-backed
override table as the fast-propagating source of truth for revocations
specifically. That adds real complexity (two ACL sources to keep
consistent, a merge rule for conflicts) and I'd only take that on if the
propagation-latency requirement were a genuine, stated business
requirement — not preemptively, since it meaningfully increases the
surface area of the one property this whole system is built around.
