---
doc_id: eng-runbook-canary-rollback
title: Canary Deployment Rollback Runbook
category: engineering_runbook
acl_scopes: [employee]
tenant_id: internal
sensitivity: standard
version: 5
---

# Canary Deployment Rollback Runbook

To roll back a canary deployment, run the `deploy rollback` pipeline job
against the affected service, which sets the canary traffic weight to
zero and redirects all traffic back to the previous stable revision.
Confirm the rollback completed by checking that the canary pod count in
the deployment dashboard has returned to zero.

Rollback of a production canary requires sign-off from the on-call
engineering lead before the rollback pipeline job is triggered, and a
follow-up incident ticket must be filed within one business day
describing the rollback trigger and blast radius.

If the rollback pipeline itself fails, escalate immediately to the
platform on-call rather than retrying more than once, since repeated
partial rollbacks can leave traffic split unpredictably across revisions.
