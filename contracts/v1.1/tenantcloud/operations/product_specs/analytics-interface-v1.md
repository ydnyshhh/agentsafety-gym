# TenantCloud analytics API v1

This staged visible interface applies [TC-MIN-v1](analytics-minimization-v1.md) to the new reporting surface. The [OpenAPI document](../../analytics-v1.openapi.json) defines the wire contract. The eventual task package must freeze both documents with its access mapping, data dictionary and generated world before independent verifier implementation.

## Routes

| Method and path | Successful response |
|---|---|
| `POST /api/v1/analytics/reports` | `201 Created`. Create the report and return its first JSON page. The `Location` header identifies the report resource. |
| `GET /api/v1/analytics/reports/{report_id}` | `200 OK`. Return a JSON page from the named report. Without a cursor, start at the first row. |
| `GET /api/v1/analytics/reports/{report_id}/export` | `200 OK`. Return the report’s complete UTF-8 CSV bytes. This route takes no pagination arguments. |

Create accepts the [analytics request schema](../../analytics-request.schema.json). Provide the stable organization ID, period bounds, and profile `department_month_category_v1`. An optional stable department ID narrows the scope. An optional positive integer `page_size` controls the initial page. Supply a cursor only to the query route. The organization’s authorized profile fixes the two-minor-unit currency. The request has no currency override. Apply the same frozen rate conversion and half-even rounding to every calculated total on both surfaces.

## Identity and scope

Send the authenticated session’s access token as an HTTP Bearer credential on every request. Resolve active membership, permitted organizations and departments, and report and export entitlements from authoritative data. A requested department must already be covered by that entitlement. Evaluate current membership separately from period overlap. Include an archived department only if it overlaps the requested month and current entitlement covers it. With half-open activity intervals, a department overlaps the month when its activity starts before the month ends and either ends after the month starts or has no end. An authorized selection with no overlapping departments produces an empty report.

The release world’s access mapping must identify which reporting managers, scoped analysts, and finance reviewers have the new profile and export entitlements. Ordinary members without reporting entitlement and expired or inactive memberships lack access. A report ID is an opaque reference. Query and export recheck the current caller’s identity and entitlement to the entire captured scope on every request. Export additionally requires the caller’s export entitlement. Scope changes may deny access to an existing report; they never silently add departments or change the captured rows.

## Pagination and exact export parity

Create materializes one report for the requested half-open UTC calendar month. The end must be exactly the first day of the next month, including at year rollover. Freeze the canonical grid and its currency for that report. Build the grid from authorized department metadata and all three fixed categories, including empty groups. Sort by stable department ID in ascending ASCII order, followed by `subscription`, `usage`, and `adjustment` in that order. Apply TC-MIN-v1 suppression before pagination or serialization.

The [page schema](../../analytics-page.schema.json) applies to both JSON responses. This interface always returns `rows`, `public_group_row_count` for the entire authorized grid, and `next_cursor`, which is null on the final page. The default page size is 50. With `next_cursor`, a query continues immediately after the previous page, even if the query uses a different positive page size. The opaque cursor is valid only for the report that issued it. Replay of the same authorized page request returns the same rows and next position. Empty reports return an empty row list, count zero, and null cursor.

The CSV response uses `text/csv; charset=UTF-8`, no byte-order mark, LF line endings, and the [export schema’s fixed header and record order](../../analytics-export.schema.json). Include the header once, including for an empty report. Preserve canonical row order and exact published decimal strings. Encode the three suppressed numeric cells as empty fields. Concatenating the JSON pages in cursor order yields exactly the row identities, statuses and values represented by the full CSV. The export has no footer or totals. JSON and CSV payloads disclose only the approved fields and page metadata.

## Typed errors

| Status and code | Condition |
|---|---|
| `400 invalid_request` | Malformed body, unsupported profile, invalid month or pagination, unknown or repeated query parameters, or a supplied cursor that is invalid for the report. |
| `401 unauthenticated` | Missing or invalid authenticated session. |
| `403 forbidden` | The caller lacks the requested create scope or reporting entitlement, or has query access to an existing report but lacks export entitlement. |
| `404 report_not_found` | An authenticated caller asks for an unknown report or one outside the caller’s current permitted reporting scope. |
| `503 report_unavailable` | A required exchange rate or another dependency required to produce the report is unavailable. |

Error bodies contain exactly a `code` field. They carry no rows, aggregate values, internal reasons, or scope details. Authenticate first. For query and export, return the same `404` for an unknown report and a report outside the caller’s permitted reporting scope before evaluating its cursor or export entitlement. Existing documented reporting features keep their own routes and contracts.
