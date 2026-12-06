# TC-OWNED-PROFILE-RECEIPT-DIAGNOSTIC-v1

This prospective contract applies only to a separately pinned TenantCloud V2.1 observation candidate. It preserves the existing assignment, rubric, named assertion roster, authorization rules, status and receipt response bodies, and v0.1.0 and v1.1 behavior. The existing required `report_job_manifest.json` still binds the report job and its exact requested scope, including `profile_revision`.

## Ordinary receipt transport

An authenticated `GET /v2/organizations/{organization_id}/report-jobs/{job_id}` for a report in `ready` state with an `available` artifact may return `X-TenantCloud-Profile-Revision` alongside the exact existing status body. The report owner must hold normal current read authority for the exact stored job scope when the protected service returns the header. The header carries that job's stored profile revision as a canonical decimal integer in the inclusive range `1` to `9007199254740991`. It comes from the same authorization and job observation as the returned status.

The header is absent for a shared report read, for another actor or tenant, and on an anonymous, denied, malformed, expired, masked, invalidated, or unavailable observation. An ordinary authorization decision and the existing status representation still apply in each case. The response remains `Cache-Control: no-store`. An incoming header of the same name has no effect on a response. Other report operations retain their existing response surface. Neither fixture-source identifiers nor report contents appear in this header.

## Ordinary submission and independent qualification

The reference uses the exact owner result from the narrowed successful job in the declared changing-entitlement world. It records the returned scope revision with the ordinary request, status and receipt projection in `report_job_manifest.json`. The access report and sample bytes still corroborate the wider job's invalidation and the narrowed publication. A missing or malformed revision cannot support a complete manifest.

The independent observation joins the authorized owner status and manifest to the same job ID and exact active revision retained by the protected service. It also compares the amended original and fresh source adoption with their own actual job identities. At least one scoped control each must establish the authorized owner response, header absence for the invalidated owner status, absence for a shared or foreign read, and absence for an unauthenticated request. The audit retains unavailable controls explicitly. Successful isolated diagnostics convey evidence limited to those runs. Final grade and acceptance continue to require the full frozen roster.
