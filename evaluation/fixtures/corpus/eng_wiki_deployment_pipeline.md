---
doc_id: eng-wiki-deployment-pipeline
title: Deployment Pipeline Overview
category: engineering_runbook
acl_scopes: [employee]
tenant_id: internal
sensitivity: standard
version: 3
---

# Deployment Pipeline Overview

Every service deploys through a three-stage pipeline: build and test,
canary rollout to 5 percent of traffic for a 30-minute bake period, then
progressive rollout to 100 percent gated on error-rate and latency SLO
checks. A failing SLO check during the bake period automatically triggers
the canary rollback runbook.

Deployments to production require an approved pull request and a passing
run of the full integration test suite; direct pushes to the production
branch are blocked by branch protection rules.

The deployment pipeline emits a deployment event to the audit log
containing the commit SHA, approver, and rollout percentage at each
stage, which is retained for 400 days for compliance review.
