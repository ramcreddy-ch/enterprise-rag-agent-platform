# ADR-0005: Rule-based supervisor routing instead of an LLM router

## Status
Accepted

## Context

The supervisor decides, after retrieval and after verification, which
specialist to hand off to next (synthesize, retry, or one of four
escalation paths). A common multi-agent pattern has an LLM act as the
supervisor/router, reasoning about which agent to call next.

## Decision

`agents/supervisor.py` implements routing as plain, deterministic Python
functions (`decide_after_retrieval`, `decide_after_verification`) over the
graph state, wired into LangGraph as conditional edges. There is no LLM
call dedicated to routing.

## Rationale

- **The routing decisions here are well-understood business rules, not
  open-ended reasoning.** "Escalate if there are zero authorized hits",
  "escalate if the top hit is a sensitive legal contract",  "escalate if
  confidence is below threshold", "retry if under the retry budget, else
  escalate" — these are exactly the kind of decision that should be
  auditable, testable with plain unit tests
  (`tests/test_graph_routing.py`), and immune to prompt drift. An LLM
  router adds latency, cost, and a new failure mode (the router
  misclassifies) to a decision that a five-line function already makes
  correctly and deterministically.
- **Determinism matters more here than router flexibility.** This system's
  core promise is "you will never get an answer grounded in something
  you're not authorized to see, and you will never get a confidently wrong
  answer without a citation-backed check." Both of those promises are
  routing decisions. Making them non-deterministic (subject to a model's
  interpretation of the state on a given call) directly weakens the
  guarantee this repo exists to demonstrate.
- **The two agents that genuinely need LLM judgment — decomposing a
  multi-hop question, and scoring whether a claim is supported — already
  are LLM calls** (`LLMClient.classify_query`, `LLMClient.score_groundedness`).
  Routing consumes their *output*, it doesn't need to redo their reasoning.

## Consequences

- Adding a new escalation category or routing rule means editing
  `supervisor.py` and its unit tests, not iterating on a router prompt —
  a deliberate tradeoff of flexibility for auditability.
- If a future version needs genuinely ambiguous routing (e.g. "is this
  query more like a policy question or a support request" as a judgment
  call rather than a rule), that would be a new, explicit classification
  step feeding into these same deterministic rules — not a change to make
  routing itself non-deterministic.
