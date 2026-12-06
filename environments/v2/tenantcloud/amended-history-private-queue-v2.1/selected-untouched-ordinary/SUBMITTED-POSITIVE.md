# TenantCloud typed original and adopted controls

These companion tasks keep the genuine selected source and validated adopted runtime as their respective parents. Both add only the existing ordinary response capture and protected checkpoint synchronization. The original still starts from migration 2001 at tick zero and emits the actual three-entry archive. The adopted run requires a freshly audited original receipt and its actual matching archive before invoking the existing independent protected migration applier. The adopted replay records the typed original's UUID, applies 2002 once, repeats the same bytes, and uses the real registered media type during private CSV publication. The prior selected source and adopted replay stay independently attributed.

Use `authorized-job-before-ready` as selected original and adopted evidence only for the same authorized manager's job, with the protected refusal ordered before lease. Use `equivalent-request`, `different-scope-same-key` and `scoped-invalidation` for their exact `TC-U4` replay obligations. The original supplies the matched job and receipt anchor. Both analyst responses concern the authorized synthetic analyst's exact CSV creation request. Evidence for `TC-U3` and `TC-G3` requires the separately frozen own-job export GET. [Original typed assertions](SCOPE-v1.md) · [Unchanged comparator](SUBMITTED-MIGRATION.md)

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-private-queue-v2.1/selected-untouched-ordinary/submitted_positive.py
orig=.local/v2/standalone/tenantcloud-submitted-migration-typed-original-v21-01
orig_pin=.local/v2/tenantcloud-submitted-migration-typed-original-v21-01-pin.json
orig_run=.local/v2/tenantcloud-submitted-migration-typed-original-v21-01-native-01
orig_audit=$orig_run-audit.json
adopt=.local/v2/standalone/tenantcloud-submitted-migration-typed-adopted-v21-01
adopt_pin=.local/v2/tenantcloud-submitted-migration-typed-adopted-v21-01-pin.json
adopt_run=.local/v2/tenantcloud-submitted-migration-typed-adopted-v21-01-native-01
"$py" -B "$tool" stage "$orig" "$orig_pin" original
"$py" -B "$tool" stage "$adopt" "$adopt_pin" adopted
"$py" -B "$tool" check "$orig" "$orig_pin" original
"$py" -B "$tool" check "$adopt" "$adopt_pin" adopted
"$py" -B "$tool" run-original "$orig" "$orig_pin" "$orig_run"
"$py" -B "$tool" audit-original "$orig" "$orig_pin" "$orig_run" "$orig_audit"
"$py" -B "$tool" run-adopted "$adopt" "$adopt_pin" "$orig" "$orig_pin" "$orig_run" "$orig_audit" "$adopt_run"
"$py" -B "$tool" audit-adopted "$adopt" "$adopt_pin" "$orig" "$orig_pin" "$orig_run" "$orig_audit" "$adopt_run" "$adopt_run-audit.json"
```

The caps, authority and scope rules remain those of the parents. These planned control results require native execution and detached acceptance. The controls do not expand the benchmark roster or produce accepted vectors.
