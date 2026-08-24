---
doc_id: eng-runbook-incident-response
title: Incident Response Runbook
category: engineering_runbook
acl_scopes: [employee]
tenant_id: internal
sensitivity: standard
version: 6
---

# Incident Response Runbook

Declare an incident by paging the on-call via the incident bot with a
severity level (SEV1-SEV4). SEV1 and SEV2 incidents require an incident
commander to be assigned within 5 minutes and a status page update within
15 minutes of declaration.

The incident commander owns communication and coordination but does not
personally perform remediation; remediation is delegated to the relevant
service owner. A scribe should be assigned to capture the timeline in the
incident channel for the post-incident review.

Once mitigated, the incident commander schedules a blameless post-mortem
within 5 business days for SEV1/SEV2 incidents, with a written report
covering root cause, timeline, and follow-up action items.
