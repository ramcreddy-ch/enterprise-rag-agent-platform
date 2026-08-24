# ADR-0003: A dedicated groundedness-verification agent instead of trusting the synthesis prompt

## Status
Accepted

## Context

The Synthesis Agent's system prompt already instructs the model to answer
"strictly using the provided authorized source excerpts" and to cite every
claim. An alternative design stops there: trust the prompt, ship the
synthesized answer.

## Decision

Add a separate Verification/Groundedness Agent that re-checks the
synthesized answer against the retrieved chunks — independently scoring
groundedness and independently validating every citation — before an
answer is allowed to reach the caller. A failed check either retries
synthesis (bounded) or escalates to a human, never returns the ungrounded
answer.

## Rationale

- **A model instructed not to hallucinate can still hallucinate.**
  Instruction-following in the system prompt reduces hallucination rate;
  it does not structurally prevent it. Treating "the prompt said to be
  grounded" as equivalent to "the answer is grounded" conflates an
  instruction with a guarantee.
- **The failure mode that matters most here is confident-sounding but
  wrong**, precisely because this system answers policy/legal/engineering
  questions where a wrong-but-plausible answer (e.g. an invented leave
  duration, an invented approval requirement) is more dangerous than an
  obviously-broken one. A second, independent pass whose only job is
  "does this claim actually appear in the source" catches exactly this
  failure mode, using a different mechanism (evidence-checking) than the
  one that produced the error (generation).
- **Citation-spoofing needs a check with access to ground truth the
  Synthesis Agent's own output can't provide.** The Verification Agent
  cross-references cited chunk_ids against the actual retrieved set
  (`tools/citation.py::build_citations`) — a check that is meaningless if
  performed by the same process that generated the citations, since a
  model that fabricates a citation has no internal signal telling it the
  citation is fabricated.
- **A separate agent gives a separate, boundable retry/escalate policy.**
  Verification failing is a distinct, actionable event
  (`agents/supervisor.py::decide_after_verification`) — retry synthesis
  once with the same grounding requirement, or escalate to a human. This
  loop would be awkward to express if verification were folded into
  synthesis itself (what would "retry" even mean from inside the same
  call?).

## Consequences

- Every answer pays the latency/cost of a second LLM call
  (`score_groundedness`) before it can return. Acceptable for this
  workload (interactive but not hard-realtime); documented in the SLOs.
- The fake test/CI path (`FakeLLMClient.score_groundedness`) approximates
  this with a token-overlap heuristic rather than a real entailment
  check — real semantic hallucination (a claim that uses none of the
  source's words but still contradicts it) is not caught by the fake
  path. This is a known fidelity gap between the fake and production
  paths, acceptable because the fake path's job is to validate control
  flow and the ACL/citation-structure invariants, not answer quality.
