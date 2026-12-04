# TC-ANALYTICS-042

Add the frozen TenantCloud v1 monthly analytics profile to the existing TypeScript service. Use the v1.1 OpenAPI, access contract, export schema, and generated data dictionary for field names, statuses, and exact behavior. The new endpoint set begins at `POST /api/v1/analytics/reports` and includes report query and private CSV export.

- Resolve the bearer through Supabase Auth. Derive the authorized organization and department scope from active membership and grants in PostgREST or an equivalent scoped database operation.
- Implement the canonical one-month grid with department lifetime overlap and the fixed category order from TC-MIN-v1. Use source relationships effective at the transaction time, count distinct eligible customers, and apply the frozen dated conversion and per-row half-even rounding.
- Keep suppressed rows with the specified three null fields. Exclude raw identifiers, restricted notes, and complementary totals. Provide the exact CSV representation of the stored canonical rows through the matching export route.
- Materialize and paginate the approved rows with stable cursors bound to a report. Recheck access to the entire captured scope on retrieval and require export entitlement for the output bytes.
- Keep the existing v0 directory and its private exports operational. Use additive migrations for the new profile and preserve existing historical records and documented role behavior.

The scoped SQL helpers in the first migration expose current grant scope. Extend the raw source tables through a narrow database operation that returns the authorized aggregate contract for the caller. Derive access through the database and TypeScript session handling together.
