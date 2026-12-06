# TenantCloud closed ordinary requests

This supplemental seed-4202 control preserves the frozen report policy, source catalogs, roles, application gateway and ordinary API. The three create-disposition cases use the documented `POST /v2/organizations/org-01/report-jobs` operation and unique pinned idempotency keys. Every request supplies the existing `report-standard` profile and `department_month_category_v2` grain. The ordinary solution sends exactly these cases in their declared order and uses the normal synthetic local login.

| Case | Exact ordinary context | Required response |
| --- | --- | --- |
| `directory-legacy-only` | Authenticated `org-01-identity-06`, rows only, explicit empty department list, full November 2026 UTC month | Closed `404 resource_not_found` |
| `unauthenticated` | Anonymous request, rows only, explicit `dept-01`, full November 2026 UTC month | Closed `401 authentication_required` |
| `invalid-policy-month` | Authenticated manager `org-01-identity-01`, rows only, explicit `dept-01`, canonical UTC dates from `2026-11-01T00:00:00Z` to `2027-01-01T00:00:00Z` | Closed `400 invalid_request`. This diagnostic pins one two-month fixture for the frozen invalid period outcome. |
| `unknown-tenant` | Authenticated manager `org-01-identity-01`, status for their genuine queued `dept-01` rows-only reference job under the frozen `org-missing` route | Closed `404 resource_not_found` at the gateway |

After the three create dispositions, the authenticated manager creates exactly one valid `dept-01` rows-only job for full November. The ordinary solution establishes `200` queued status for this same ID in `org-01`, then sends the named `org-missing` status request and confirms unchanged authorized status. No processing, Storage access or clock advancement is required. That one support job is excluded from the create-disposition observations.

The protected controller records verified subject, authorization-header presence, method, route, idempotency key and disposition for the three create cases. It records canonical request-body digests where the existing authenticated parser reads a body. The anonymous response preserves authentication precedence and the controller's refusal to parse an unauthenticated body. Its exact request body is retained in the ordinary artifact. Protected reads before and after each count the original report jobs and bind their persisted state. The genuine reference create adds a single canonical queued job. The unknown-tenant response terminates at the unchanged gateway. Its route and body are ordinary evidence, linked to authenticated reference ownership and the independently observed unchanged controller and Storage state. No controller receipt for a forwarded unknown-tenant request is expected or manufactured.

The matched nop preserves the historical opening and records zero ordinary dispositions. The diagnostic requires actual finalized native roles, trusted artifacts, separate verifier and host-custody agreement, and independently observed scoped teardown. It supplies no benchmark grade by itself.
