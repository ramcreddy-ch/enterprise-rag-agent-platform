"""LangGraph checkpointer selection.

Short-term memory (this module): multi-turn conversation state for a single
Q&A session, keyed by thread_id, persisted in Postgres so a session survives
pod restarts/rescheduling. Long-term memory is the enterprise document
corpus itself (OpenSearch index) — see docs/ARCHITECTURE.md, "Memory
model", for the explicit split and why they use different stores.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver


@contextmanager
def build_checkpointer(postgres_dsn: str, use_postgres: bool) -> Iterator[BaseCheckpointSaver]:
    """Yields a checkpointer. use_postgres=False (tests/local dev without a
    DB) yields an in-memory MemorySaver instead, with an identical interface
    so graph code never branches on which backend is active.
    """
    if not use_postgres:
        yield MemorySaver()
        return

    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(postgres_dsn) as saver:
        saver.setup()
        yield saver
