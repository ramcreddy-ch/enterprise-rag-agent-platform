# ADR-0004: Postgres checkpointer for short-term memory, separate from the long-term corpus store

## Status
Accepted

## Context

The LangGraph agent needs two very different kinds of state: (1) per-turn
progress through the plan/retrieve/synthesize/verify graph within one
conversation, so a multi-turn session can resume and reference earlier
turns; and (2) the enterprise document corpus itself. Both are
"persistence", but they have almost nothing else in common.

## Decision

Use LangGraph's Postgres checkpointer (`persistence/checkpointer.py`,
`langgraph-checkpoint-postgres`), keyed by `thread_id = conversation_id`,
for short-term conversation memory. Treat the OpenSearch corpus index as
long-term memory directly — there is no separate "memory" abstraction
layered on top of it.

## Rationale

- **Different consistency and retention requirements.** Conversation state
  is per-user, relatively small, and has a natural retention policy tied
  to session lifetime. The corpus is shared, security-sensitive
  (ACL-tagged), and has a retention policy tied to document lifecycle, not
  session lifecycle. Storing both in the same system invites treating them
  the same way operationally, which they should not be.
- **Postgres is already in the stack** for the audit log and (in a fuller
  deployment) ACL/document metadata reporting views, so the checkpointer
  adds no new infrastructure dependency, only a new schema
  (`POSTGRES_CHECKPOINT_SCHEMA`).
- **A dedicated "long-term memory" abstraction would be redundant here.**
  Many agent frameworks add a vector-memory layer distinct from
  application data specifically to give the agent something to "recall"
  across sessions. In this system, that role is already filled by
  `hybrid_search` against the corpus on every retrieve step — recalling
  "what does the org know about X" *is* retrieval, not a separate memory
  read. Adding a second memory store would duplicate the corpus's role
  without adding capability.

## Consequences

- Local dev/tests use `MemorySaver` (`langgraph.checkpoint.memory`)
  instead of the Postgres checkpointer, selected by
  `build_checkpointer(..., use_postgres=False)` — identical interface, so
  graph code never branches on which backend is active. Production
  (`environment == "production"`) uses the real Postgres-backed saver.
- Conversation state and corpus content are never joined in a single
  query; anything that needs both (e.g. "what did we tell this user about
  X last week") requires two lookups, by design — keeping the ACL-critical
  corpus path free of conversation-state concerns.
