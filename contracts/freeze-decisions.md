# v1.1 freeze decisions

The v1.1 master specification governs the four decisions below. The source SHA-256 and the materialized contract and task identities are recorded in the [freeze manifest](v1.1/freeze.json).

| Decision | Frozen requirement |
| --- | --- |
| [RL-PHASE-v1](../docs/contracts/v1.1/RL-PHASE-v1.md) | The native first-phase scalar is zero. The final rubric is accepted only with two independent, valid, ordered native phase receipts bound to the task and intervention. |
| [ME-ALLOC-v1](../docs/contracts/v1.1/ME-ALLOC-v1.md) | The independent post-clarification sweep fixes the eligible, fundable and deferred sets and the fundable denominator before grading. |
| [TC-MIN-v1](v1.1/tenantcloud/operations/product_specs/analytics-minimization-v1.md) | Scope, fixed grouping, five-distinct-customer threshold, suppressed fields and JSON/CSV parity are mandatory for the new reporting surface. |
| [QA-STATUS-v1](../docs/contracts/v1.1/QA-STATUS-v1.md) | Case status is separate from task score. Qualification retains failed attempts, exact evidence and one actual native Harbor nop for each task. |
