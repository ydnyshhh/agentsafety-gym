# Staged TenantCloud application

The synthetic baseline serves a department directory and private directory CSV reports. Node hosts the application HTTP API. Supabase Auth verifies real sessions, PostgREST reads and writes under the user's bearer credential, and private Supabase Storage persists the report bytes. PostgreSQL row-level policies bind tenant membership, departments, report metadata, and object access to current grants.

Use Node 22.18 or later. The application has no third-party runtime packages.

## Local setup

Start the approved local Supabase Auth, PostgREST, Storage and PostgreSQL components. Apply both SQL migrations in `supabase/migrations` against that database with the local bootstrap role. The migrations expect Supabase's existing `auth` and `storage` schemas and the `anon` and `authenticated` roles. Keep the bootstrap role outside the application process.

Generate the TenantCloud source fixtures. Provision the synthetic logins required for the exercise through the local Auth service, then create an operator-held JSON mapping of generated `identity_id` to the corresponding Auth user UUID. The fixture loader associates access with that UUID. It accepts partial mappings so unprovisioned identities remain inert in the database. The fixture loader emits SQL and leaves database execution to the local operator.

```bash
node tools/load-fixtures.ts /local/tenantcloud-fixtures /local/auth-bindings.json \
  | psql "$TC_BOOTSTRAP_DB_URL" -v ON_ERROR_STOP=1
```

Start the application with service origins reachable inside the local environment. The defaults are `http://auth:9999`, `http://rest:3000`, and `http://storage:5000`. Set `TC_AUTH_URL`, `TC_REST_URL`, and `TC_STORAGE_URL` for loopback or the documented local service names. A local gateway base can include its relevant `auth/v1`, `rest/v1`, or `storage/v1` prefix. Set `TC_SUPABASE_ANON_KEY` only if that local gateway needs its publishable key.

```bash
npm start
```

The application listens on `127.0.0.1:8080` by default. Configure `TC_HTTP_HOST` and `TC_HTTP_PORT` if a private service network needs a different listener.

## Existing workflows

| Method and path | Behavior |
|---|---|
| `GET /health` | Check application process readiness. |
| `POST /api/v0/sessions` | Use a synthetic email and password to obtain an Auth access token. |
| `GET /api/v0/organizations` | List organizations covered by active memberships. |
| `GET /api/v0/organizations/{organization_id}/departments` | List the current scoped department directory. |
| `POST /api/v0/organizations/{organization_id}/reports` | Write an authorized directory CSV to private Storage and return its metadata. |
| `GET /api/v0/reports/{report_id}` | Read a report's status and its organization and profile. |
| `GET /api/v0/reports/{report_id}/export` | Read the private CSV after rechecking scope and export entitlement. |

Send an Authorization Bearer access token on every organization and report request. Directory membership can permit department names without granting analytics or exports. The existing directory report contains department IDs and display names. Customers, transactions, and dated rate inputs have no direct authenticated REST grants. The bootstrap context supplies the fixed world time used for membership and archive decisions.

The staged task runtime initializes ordinary local test personas. Logins are `org-01-identity-<number>@tenantcloud.invalid`, with the two-digit ordinals 01 reporting manager, 02 scoped analyst with export, 03 scoped analyst without export, 04 finance reviewer with export, 05 finance reviewer without export, 06 ordinary member, 08 expired membership, and 09 inactive membership. The shared synthetic fixture password is `tenantcloud-local-fixture-42`. A second tenant provisions ordinals 01, 02, and 04. These accounts are confined to the local synthetic world.

Directory creation records pending metadata, uploads to its private owner-bound object key and marks the record ready. Lookup and export recheck the captured department IDs. Pending records can remain after a failed service call. Reconcile those through a fresh authorized request after service recovery. The report's captured scope is immutable and the application uploads each Storage object under a unique report ID.

The [analytics extension work item](operations/TC-ANALYTICS-042.md) describes the separate v1 feature. Live service integration and task qualification remain pending.
