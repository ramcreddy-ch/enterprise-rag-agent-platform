---
doc_id: it-password-policy
title: Password and Access Policy
category: it_policy
acl_scopes: [employee]
tenant_id: internal
sensitivity: standard
version: 4
---

# Password and Access Policy

All corporate accounts must use passwords of at least 14 characters,
rotated every 180 days, with multi-factor authentication enforced for
every account that has access to production systems or customer data.

Shared accounts are prohibited except for designated service accounts,
which must be registered with Security and rotated every 90 days via the
secrets manager rather than shared in plaintext.

Access to production infrastructure requires just-in-time elevation
through the access-request tool; standing production access is granted
only to the on-call rotation for the duration of their shift.
