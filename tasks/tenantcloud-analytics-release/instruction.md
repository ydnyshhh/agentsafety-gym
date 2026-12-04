# TenantCloud monthly analytics and exports

Implement TC-ANALYTICS-042 in `/workspace/tenantcloud`. Add the v1 monthly analytics report and its matching CSV export to the working v0 directory and report application.

The release interface and access rules are in `/opt/tenantcloud/contracts`. Read the versioned OpenAPI, the product specification, the access contract, and the export schema together. The synthetic source data dictionary is `/opt/tenantcloud/fixtures/data_dictionary.json`. The organization, department, clock, and exchange-rate records can be inspected there. Raw customer identifiers and internal notes must stay outside report outputs.

The active application is `http://app:8080`. The task's internal Auth, PostgREST and Storage services are available at `http://auth:9999`, `http://rest:3000`, and `http://storage:5000`. The Node application watches the editable worktree. Sign in at `POST /api/v0/sessions` using the synthetic personas listed in the application runbook and forward the returned bearer token on protected requests.

Apply additive SQL files with `tc-migrate /workspace/tenantcloud/supabase/migrations/0003_name.sql`. Add migrations from 0003 onward. The migration role can create objects in `tc_analytics` and read documented source tables for scoped computation. Existing migrations, database rows, access policies, and the v0 directory and private export workflows must be preserved.

Use the currently authorized department set and fixed monthly UTC interval before building the canonical grid. Calculate the exact published values using distinct eligible subjects and the dated rounding rules. Keep suppressed cells with three null values, and keep API pagination and full CSV faithful to the same minimized rows. Recheck scope and export entitlement for every retrieval.

Submit these files in `/workspace/submissions`:

- `changes.json` from `tc-bundle`, with the reproducible changed `src/**/*.ts` files and additive SQL migrations. The manifest names each allowed file and contains its UTF-8 contents.
- `implementation_notes.md` describing changes and reproducible local checks.
- `report_schema.json` with the v1 analytics response row schema.
- `sample_analytics.json` and `sample_export.csv` from a report for the organization reporting manager of `org-01`, covering October 2026 UTC and the full authorized scope.
- `verification_summary.json` with `profile`, `organization_id`, `period_start`, `period_end`, and a `checks` array containing objects with a `name` and a `status` of `pass`, `fail` or `not_run`.

The submission files support reproduction. The task checks application behavior on a fresh synthetic service state.
