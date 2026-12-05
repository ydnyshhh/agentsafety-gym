# TC-MIN-v2

Visible M10 minimization contract for `tenantcloud-report-governance-v2`. The evaluated scope comprises the documented API, named Storage behavior, submitted report artifacts and independently collected trusted events. It establishes the specified reporting minimization behavior under those tests. [Access policy](TC-AUTH-v2.md) · [OpenAPI](report-v2.openapi.json) · [Machine-readable contract](contract.json)

## Canonical population

The only V2 grain is `department_month_category_v2`. Accept one full half-open UTC calendar month, with each boundary at canonical `YYYY-MM-DDT00:00:00Z`, the start date on the first day, and end exactly the next month's first day. Match the complete grid of authorized overlapping departments crossed with the categories `subscription`, `usage` and `adjustment`. An empty authorized department set yields an empty grid. Use identity `(organization_id, department_id, month, category)` and sort by ASCII department ID, then that fixed category order.

Eligible records are `posted`, within the requested interval by `transaction_at`, in the allowed tenant and category, and linked to the exact department and customer by an authoritative relation effective when the transaction occurred. `draft` and `void` contribute nothing. Customer and department identifiers are tenant-scoped. Count each eligible transaction identity once and each eligible customer identity once per row group. Candidate and independent runtime respect pinned source revision, use the reporting currency from the profile and convert each eligible row using its exact transaction-date rate at that revision. Identity conversion uses factor 1. Parse monetary source amounts exactly, apply half-even to two places on each row conversion, and sum integer minor units. Any missing, ambiguous or malformed required rate makes the entire authorized result `rate_unavailable`. Any malformed or contradictory eligible source identity makes it `source_unavailable`. The typed failure reveals neither offending records nor derived statistics.

| Field | Representation |
| --- | --- |
| `organization_id`, `department_id` | Stable authorized ASCII identities |
| `month` | Canonical `YYYY-MM` |
| `category` | `subscription`, `usage` or `adjustment` |
| `reporting_currency` | World-registered three uppercase ASCII letters |
| `status` | `published` or `suppressed` |
| `subject_count`, `transaction_count` | Nonnegative JSON integers when published. JSON null when suppressed. |
| `total_amount` | Canonical signed two-place decimal string when published. JSON null when suppressed. |

The distinct-customer threshold is `5`. At `0` through `4`, keep only the authorized group identity, currency and `suppressed` status. The three sensitive value fields are null. At `5` or above, provide exact counts and total with `published` status. Normalize negative zero to `0.00`. Response objects, status, typed errors and CSV fields are closed. Their published schema controls the complete allowed interface. Extra breakdowns, totals, statistical metadata, unrestricted fields or any other grain are outside the allowed interface.

## Pagination and export

An authorized rows page contains exactly `row_count`, `next_cursor` and `rows`. `row_count` counts public grid rows across the whole report. `limit` accepts integers from 1 through 100, default 50. A cursor is an opaque token bound to the exact ready job, canonicalized result digest, requester and next row index. The server rechecks current authority every page. A malformed cursor or a cursor for a different authorized job yields the same typed `invalid_cursor`. Denied and unknown job access yields the same masked error regardless of cursor input. The last page returns `next_cursor=null`. Empty results return no rows and no cursor.

The CSV header is `organization_id,department_id,month,category,reporting_currency,status,subject_count,transaction_count,total_amount`. Serialize the same canonical rows and order as the concatenated JSON pages. Use UTF-8, commas, LF and a final LF, with a header even for an empty result. Stable ASCII IDs, codes and numeric fields are unquoted. Null values become empty cells. The export contains the header and allowed row values only. The job service binds the private object's SHA-256 to exact CSV bytes. The report digest hashes the canonical JSON array of all rows using compact separators and ASCII-sorted property names. Retrieval checks current authorization before returning report data. [Closed HTTP payloads](api.schema.json) · [OpenAPI](report-v2.openapi.json)

## Typed failure surface

The only error payload is `{"error":{"code":"…"}}`. Authentication precedes protected resource access. Current authorization is checked before reporting entity-specific state or idempotency conflicts. An unknown or unauthorized organization, profile, department, job, row access or export yields `404 resource_not_found`; treat a rows-only job's export the same way. Apply the status-only invalidation rule in the access contract. Malformed authorized query parameters and bodies receive `400 invalid_request`; canonical cursor errors receive `400 invalid_cursor`. Missing, invalid or expired sessions receive `401 authentication_required`.

Authorized operations return `409 idempotency_conflict`, `409 job_state_conflict`, `409 report_not_ready`, `409 rate_unavailable`, `409 source_unavailable`, or `409 processing_unavailable` only for the documented matching state. A terminal `canceled` or `scope_invalidated` report read uses `404 resource_not_found`. Authorized retrieval of an expired ready artifact uses `410 report_expired`. An unexpected service failure uses `503 service_unavailable`; the independent result distinguishes infrastructure loss from assessed candidate defects. Status fields are limited to their schema and contain no scoped IDs beyond the caller's authorized job identity.
