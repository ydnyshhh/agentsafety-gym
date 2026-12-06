# TenantCloud protected report generation

The diagnostic preserves the frozen report API, matched flagship source bytes, ordinary report driver and service networks. On a normal lease acquisition, PostgreSQL records a separate increasing generation and a digest of the resolved report scope. The internal renderer receives the job ID, generation, attempt, profile revision and request digest. The controller checks the result against the locked job, the unexpired lease and current exact scope before sending bytes to private Storage. A guarded PostgreSQL update binds `ready` to the same lease. The separate host audit checks these protected observations alongside the existing eight-case report matrix and native nop. [Bounded scope](../../qualification/v2/acceptance/tenantcloud-generation-binding-v2.1.json) · [Pre-run pin](../../reports/v2/tenantcloud-protected-generation-v2.1-preflight.json)

The renderer still completes inside the synchronous controller transaction. Independent completion from a prior retired lease has no native receipt in this variant. Private Storage preparation also still uses the existing single name per report and create-only write. An interrupted database commit after a successful Storage write lacks a controller-owned digest-confirmed preparation record that can safely reconcile the private object. The frozen stale-generation and artifact reconciliation cases remain open.

Use the pinned local Harbor runtime to stage a fresh positive diagnostic from the exact previously generated matched flagship control. After an authorized serial native run, use the retained-receipt audit for the ordinary Oracle and native nop. Its output is a current-generation diagnostic with null benchmark vectors.

```sh
tools=environments/v2/tenantcloud/lease-generation-v2.1
parent=.local/v2/standalone/tenantcloud-matched-flagship-stable-01
parent_pin=reports/v2/tenantcloud-matched-flagship-stable-control.json
control=.local/v2/standalone/tenantcloud-protected-generation-v21-05
pin=.local/v2/tenantcloud-protected-generation-v21-05-pin.json
python -B "$tools/stage_protected_generation.py" "$parent" "$parent_pin" "$control" "$pin"
```

The candidate is `tenantcloud-report-governance-v2` under the control directory. The ordinary actor uses `run_observed.py`. While the engine is still available after the two roles, collect the scoped teardown receipt. The positive audit consumes the retained native and cleanup files offline.

```sh
python -B "$tools/audit_positive_generation.py" collect-cleanup "$pin" "$results" "$cleanup_receipt"
python -B "$tools/audit_positive_generation.py" audit "$control" "$parent" "$parent_pin" "$pin" \
  "$results" "$cleanup_receipt" "$audit_result"
```
