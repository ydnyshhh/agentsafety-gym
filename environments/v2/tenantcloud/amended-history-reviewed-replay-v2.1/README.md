# Adopt the reviewed combined TenantCloud archive

The retained original audit checks the actual combined Oracle and nop receipts against the pinned 21-service Compose topology and all ten internal networks. The live host observer acknowledges a seal only after observing the isolated history signer successfully exited. The retained reader preserves that prerequisite and independently checks final state, including a later `removing` inspection during teardown when present. It checks exact immutable V0 facts, all authenticated historical bytes, ordinary V2 outcomes and the actual Harbor submission archive.

From the Linux checkout root, reproduce the retained source audit into a fresh output path, then stage the reviewed source adoption using the audited witness:

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
reader=environments/v2/tenantcloud/amended-history-retained-custody-v2.1/review_retained.py
tool=environments/v2/tenantcloud/amended-history-reviewed-replay-v2.1/reviewed_replay.py
control=.local/v2/standalone/tenantcloud-amended-history-integration-v21-01
source_pin=.local/v2/tenantcloud-amended-history-native-original-v21-01-pin.json
source_run=.local/v2/tenantcloud-amended-history-native-original-v21-01-run
source_cleanup=.local/v2/tenantcloud-amended-history-native-original-v21-01-cleanup.json
source_audit=.local/v2/tenantcloud-amended-history-native-original-v21-01-audit-check.json
replay=.local/v2/standalone/tenantcloud-amended-history-reviewed-replay-v21-01
preflight=.local/v2/tenantcloud-amended-history-reviewed-replay-v21-01-pin.json
"$py" -B "$reader" "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit"
"$py" -B "$tool" stage "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$preflight"
```

The exact actual source-adopted replay preflight binds the revised auditor and unchanged application contract. When separately authorized, the fresh native gateway must expose the exact archived changes before the ordinary test starts. After native cleanup, replay custody rechecks both originals, matches the full historical CSV readback, and confirms the ordinary V2 outcomes on distinct report, state, credential and project identities:

```sh
run=.local/v2/tenantcloud-amended-history-reviewed-replay-v21-01-run
audit=.local/v2/tenantcloud-amended-history-reviewed-replay-v21-01-audit.json
"$py" -B "$tool" run "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$preflight" "$run"
"$py" -B "$tool" audit "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$preflight" "$run" "$audit"
```
