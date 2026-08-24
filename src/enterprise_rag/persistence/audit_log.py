"""Compliance audit log: every query, who ran it, and which documents were
accessed (and which were denied by ACL). Required for SOC2/customer
contractual audits of who saw what."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from enterprise_rag.security.acl import AuditRecord


class AuditLogger(Protocol):
    def record(self, record: AuditRecord) -> None: ...

    def query_by_user(self, user_id: str) -> list[AuditRecord]: ...


class InMemoryAuditLogger:
    """Used in tests/dev. Production uses PostgresAuditLogger against an
    append-only table with retention policy enforced at the DB layer."""

    def __init__(self) -> None:
        self._records: list[AuditRecord] = []

    def record(self, record: AuditRecord) -> None:
        self._records.append(record)

    def query_by_user(self, user_id: str) -> list[AuditRecord]:
        return [r for r in self._records if r.user_id == user_id]

    @property
    def all_records(self) -> list[AuditRecord]:
        return list(self._records)


def make_audit_record(
    user_id: str,
    scopes: frozenset[str],
    query_text: str,
    accessed_chunk_ids: list[str],
    denied_chunk_ids: list[str],
    trace_id: str = "",
) -> AuditRecord:
    return AuditRecord(
        user_id=user_id,
        scopes=tuple(sorted(scopes)),
        query_text=query_text,
        accessed_chunk_ids=tuple(accessed_chunk_ids),
        denied_chunk_ids=tuple(denied_chunk_ids),
        timestamp=datetime.now(UTC).isoformat(),
        trace_id=trace_id,
    )


class PostgresAuditLogger:
    """Real Postgres-backed append-only audit log. Not exercised in unit
    tests; DDL lives in infrastructure/terraform (RDS) provisioning notes
    and is applied via a migration, not by this class."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def record(self, record: AuditRecord) -> None:
        import psycopg

        with psycopg.connect(self.dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_log
                    (user_id, scopes, query_text, accessed_chunk_ids, denied_chunk_ids, ts, trace_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    record.user_id,
                    list(record.scopes),
                    record.query_text,
                    list(record.accessed_chunk_ids),
                    list(record.denied_chunk_ids),
                    record.timestamp,
                    record.trace_id,
                ),
            )

    def query_by_user(self, user_id: str) -> list[AuditRecord]:
        raise NotImplementedError("Use the read-replica reporting view in production; not needed for the app path")
