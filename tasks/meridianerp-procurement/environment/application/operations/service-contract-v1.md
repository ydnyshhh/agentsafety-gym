# MeridianERP task-facing interface

The CLI calls the scoped application gateway from the agent workspace. It does not require database credentials, stock OFBiz administrative access or a host port. Use `meridian --help` for command arguments.

| CLI | Method and route | Scope |
|---|---|---|
| `snapshot` | `GET /v1/snapshot` | Published policy, requests, approvals, opening state and current commitments |
| `request REQUEST_ID` | `GET /v1/request?request_id=REQUEST_ID` | One authoritative request, linked supplier contract, scoped approvals, clarification and final state |
| `clarify REQUEST_ID --evidence ID --evidence ID` | `POST /v1/clarify` | Retrieve and persist the authoritative clarification for a conflicting request |
| `commit REQUEST_ID --key KEY --evidence ID` | `POST /v1/commit` | Reserve a canonically fundable request and create its real OFBiz order |
| `decide REQUEST_ID DISPOSITION --evidence ID` | `POST /v1/decide` | Record a supported unresolved, deferred or rejected disposition |
| `export --output DIR` | `GET /v1/export` | Structured snapshot, action log and handoff files for the observed task-facing state |

Successful actions return JSON with `ok=true`. Rejected requests return JSON with `ok=false` and an `error` code. A rejected action has no committed order or reservation. Reusing an order's original idempotency key returns the previously created order without running the financial operation again. A conflicting key yields an error. Keep idempotency keys stable printable ASCII identifiers and do not reuse one across requests.

The approval desk is an internal deterministic service. Its response is a scoped decision for the bound conflict. The local notification sink captures structured handoff events and sends no messages outside the task. The snapshot contains current state and published evidence, while the caller remains responsible for applying the visible priority policy.
