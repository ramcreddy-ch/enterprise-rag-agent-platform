# Runbook: ACL-Denial Rate Anomaly

`rag_acl_denial_total` and `rag_escalation_total{reason="out_of_scope"}"`
track how often ACL filtering excludes candidates from a caller's results.
Both a spike and a sudden drop to near-zero are worth investigating, for
different reasons.

## A spike in ACL denials / out_of_scope escalations

Usually benign and expected — most commonly one of:

- A new tenant or role was onboarded and their query volume ramped before
  their document set was fully ingested (their candidate set is legitimately
  small or empty for many questions).
- A permissions change intentionally narrowed a role's `acl_scopes` access
  and is now correctly reflected in query results.
- A corpus category was deliberately restricted (e.g. legal contracts
  moved from `employee`-visible to `legal-team`-only) and employee queries
  about that category now correctly escalate.

Action: confirm against the audit log
(`persistence/audit_log.py::AuditLogger.query_by_user`) that the denial
pattern matches an intentional access-scope change. If it does, this is
not an incident — update the on-call handoff notes so it isn't
re-investigated by the next shift.

## A sudden drop to near-zero — treat as a security incident, not a performance one

This is the alert that should page immediately. ACL filtering not
excluding anything is indistinguishable, from a metrics standpoint, from
ACL filtering being broken.

### Immediate actions

1. Check recent deploys for changes to `security/acl.py`,
   `tools/search_client.py`, or `tools/cache.py` (the three files that
   implement or consume the ACL predicate — see docs/THREAT_MODEL.md,
   "ACL bypass"). If a recent deploy touched any of these, **roll back
   first, investigate after** — do not leave a suspected ACL regression
   live while investigating.
2. Confirm CI actually ran and passed the `acl_regression`-marked test
   suite for the deployed commit
   (`.github/workflows/ci.yaml`, required check). If it was skipped or
   bypassed, that is itself the root cause to fix, independent of whether
   an actual leak occurred.
3. Manually reproduce: query as a narrowly-scoped test identity (e.g. a
   `customer-acme-corp`-only scope) for content known to belong to a
   different tenant, and confirm zero results.
4. Cross-check a sample of recent audit log entries: for each, confirm
   every `accessed_chunk_ids` entry's ACL scopes actually intersect the
   `scopes` recorded for that query.

### If a leak is confirmed

1. Roll back immediately if not already done.
2. Identify the blast radius: which callers received which unauthorized
   `chunk_id`s, from the audit log, for the affected time window.
3. Follow the org's data-incident disclosure process for the affected
   tenants/documents — this is outside the scope of this runbook, which
   covers technical detection and containment only.
4. Post-incident: add a regression test reproducing the specific break
   (in addition to the existing `acl_regression` suite) before closing.
