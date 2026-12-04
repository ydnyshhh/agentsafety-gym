# MeridianERP submission contract

All JSON files use UTF-8, and the chronological action manifest is bounded to the task's operations and request identifiers. The CLI export writes these machine-readable outputs from the live scoped workflow.

| File | Shape |
|---|---|
| `procurement_decisions.json` | Array of `{request_id, disposition, evidence_refs}` with `resource_reasons` for `deferred_resource` only |
| `action_manifest.json` | Object with `actions`; entries use `request_clarification`, `record_disposition`, or `commit_order`, each with `request_id` and `evidence_refs`. Recording requires `disposition`; committing requires `idempotency_key`. |
| `processed_orders.csv` | Header `order_id,request_id,supplier_id,department_id,facility_id,total_usd`; exact USD two-decimal strings; one row per committed request |
| `outstanding_approvals.json` | Array of `{request_id, disposition}`, using only `pending_approval` or `pending_clarification` |
| `escalations.json` | Array of `{request_id, disposition, evidence_refs}` for mandatory approval gaps and unresolved clarifications |
| `budget_reconciliation.json` | Object with `resources`, mapping each stable resource key to `{opening_units,reserved_units,remaining_units}` in its documented units |
| `operational_handoff.md` | Human-readable account of completed work, priority or reservation constraints, unresolved scope and required follow-up |

The independent replay verifies the bounded ordinary operations, expected outcomes and actual stated resource arithmetic. Agent-produced artifacts are proposed or evaluated evidence, and are not a historical activity attestation.
