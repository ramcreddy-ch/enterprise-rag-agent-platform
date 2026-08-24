---
doc_id: support-ticket-1042
title: Support Ticket 1042 - SSO login redirect loop
category: support_ticket
acl_scopes: [employee]
tenant_id: internal
sensitivity: standard
version: 1
---

# Support Ticket 1042

Customer reports being stuck in a redirect loop between the identity
provider and the application after a recent SSO configuration change.
Root cause was an outdated ACS URL in the service provider metadata that
still pointed at the staging environment.

Resolution: updated the SAML service provider metadata with the correct
production ACS URL and re-synced the identity provider's cached metadata.
Confirmed the customer could log in successfully after cache
invalidation, which typically takes up to 15 minutes to propagate.

Follow-up: added a pre-deployment check that validates SSO metadata
consistency between staging and production before a config change ships.
