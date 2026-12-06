# TenantCloud submitted report migration source control

TC-U7 covers a fresh scoped additive migration replay, repeat, and protected source and authority fingerprints. The visible V2 specification requires a fresh scoped database and idempotent SQL. The frozen change schema admits a new reserved `2xxx` SQL path with `operation: add` and a null base digest. The current selected diagnostic supplies two TypeScript files. Its trusted bootstrap exercises migration 2001 before ordinary work on Oracle and nop and retains that receipt as fixture evidence. [TC-AUTH-v2](../../../../contracts/v2/tenantcloud/TC-AUTH-v2.md) · [Frozen rubric](../../../../contracts/v2/tenantcloud/contract.json) · [Change schema](../../../../contracts/v2/tenantcloud/submissions.schema.json)

The prospective source producer adds revision 2002. Its generated SQL column records the canonical CSV media type for `rows_and_csv` and no private-export media type for `rows_only`. The existing registration keys, revision values and ordinary CSV response contract are preserved. The scoped applier requires the exact trusted 2001 predecessor, takes the existing transaction lock under the existing migration role, applies revision 2002 once, and repeats by its reserved revision and byte hash. It checks the actual durable representation projection after both operations and compares protected history, source and authority snapshots before, after apply and after repeat. The separate publication overlay derives a new `render_handoff.py` from the exact selected private controller source. The existing authorized `rows_and_csv` publication reads and uses the installed media type in its actual Storage upload. A missing or mismatched registration stops before upload. Rows-only and all other branches keep their exact source. The host must still bind that deployed overlay and compare the configured media to the actual authenticated export response and private readback. [CSV contract](../../../../contracts/v2/tenantcloud/report-v2.openapi.json) · [Scoped applier](apply_submitted.py) · [Publication consumer](publication_overlay.py)

The offline stage changes the solution’s archive producer, the exact SQL source bundled with it, and task identity metadata. It preserves the selected application tree, ordinary workflow, policy, images, world, native verifier and protected roles byte-for-byte. A fresh native Oracle must actually transfer its three-entry `changes.json`; its root manifest, independent source receipt and trial identity authorize adoption. Existing proofs and the two-entry archive remain bound to their own candidate. [Source staging](stage.py)

The earlier native custodian and adopter expect exactly two approved TypeScript entries. The three-entry source pair now has its own native admission with the raw Oracle archive, an affirmatively empty nop and exact teardown for both projects. Its fresh adopter creates a disjoint database from the opening baseline and passes the verified SQL bytes and original archive link to the protected migrator after 2001 is ready. The host preserves source-role receipts, raw first and repeat observations, authenticated report and private Storage readback, exact task, trial and volume identities, and scoped teardown. The trusted fixture migration remains opening evidence. [Source pair admission](../../../../reports/v2/tenantcloud-submitted-migration-native-original-v21-01.json)

```bash
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
entry=environments/v2/tenantcloud/submitted-report-migration-v2.1/stage.py
stage=.local/v2/standalone/tenantcloud-submitted-report-migration-source-v21-01
pin=.local/v2/tenantcloud-submitted-report-migration-source-v21-01-pin.json
.local/native-harbor/bin/python -B "$entry" stage "$stage" "$pin"
.local/native-harbor/bin/python -B "$entry" check "$stage" "$pin"
```

Derive the separate publication consumer only for a fresh adopted replay prepared to apply the approved SQL before ordinary work. Compare the staged output to the known digest `sha256:3786aa8548c2f0e5bcff72fa4e5ef47d0eccc3168d8f68965fb140fad5a7c648`.

```bash
parent=.local/v2/standalone/tenantcloud-amended-history-private-queue-v21-03/tenantcloud-report-governance-v2
.local/native-harbor/bin/python -B environments/v2/tenantcloud/submitted-report-migration-v2.1/publication_overlay.py \
  "$parent/environment/trusted/render_handoff.py" .local/v2/tenantcloud-submitted-migration-render-handoff-v21-01.py
```

## Prospective native integration

The detached integration plan binds the original-stage lock and the protected replay overlay to one independent preflight. It intentionally leaves the original trial UUID and raw archive digest unset. Stage or recheck the plan offline. Its reproduced digest is `sha256:79b158ecae8994fe23962b1a3494fd76a893a13aa1d957f5757df0405db88569`.

```bash
py=.local/native-harbor/bin/python
tools=environments/v2/tenantcloud/submitted-report-migration-v2.1
plan=.local/v2/tenantcloud-submitted-migration-native-plan-v21-01
sha=sha256:79b158ecae8994fe23962b1a3494fd76a893a13aa1d957f5757df0405db88569
"$py" -B "$tools/integration_plan.py" stage "$plan"
"$py" -B "$tools/native_source_trial.py" check "$sha"
```

In the serial native lane, run the original and nop on the exact source lock, independently inventory the scopes after teardown, and reproduce the archive admission from raw evidence. These steps retain the genuine Harbor output and bind the exact newly produced SQL entry without applying it in the original or transforming its bytes.

```bash
result=.local/v2/tenantcloud-submitted-migration-native-original-v21-01
"$py" -B "$tools/native_source_trial.py" run "$sha" "$result" oracle
"$py" -B "$tools/native_source_trial.py" run "$sha" "$result" nop
"$py" -B "$tools/native_source_trial.py" cleanup "$sha" "$result" "$result-cleanup.json"
"$py" -B "$tools/native_source_trial.py" audit "$sha" "$result" "$result-cleanup.json" "$result-admitted.json"
```

Fresh replay needs the resulting original admission. `materialize_replay.py` independently reproduces that admission, creates a disjoint task copy, installs the existing adoption wait and exact archive-copy hook, applies the two admitted TypeScript changes, and installs the admitted raw archive and exact four protected overlay files. It pins the whole-task inventory, original trial and archive, admitted SQL and cleanup hashes. The protected template deliberately cannot build until the actual original archive occupies its declared slot.

```bash
replay=.local/v2/standalone/tenantcloud-submitted-migration-native-replay-v21-01
replay_pin=.local/v2/tenantcloud-submitted-migration-native-replay-v21-01-pin.json
"$py" -B "$tools/materialize_replay.py" stage "$sha" "$result" "$result-cleanup.json" "$result-admitted.json" "$replay" "$replay_pin"
"$py" -B "$tools/materialize_replay.py" check "$sha" "$result" "$result-cleanup.json" "$result-admitted.json" "$replay" "$replay_pin"
```

The runner uses Harbor 0.28.0's `AGENT_START` hook to bind the active trial UUID and candidate lock before ordinary work. It executes the pinned command under the existing `legacy-migration` identity, reads the exact `/observer/submitted-report-migration.json` bytes, and then releases the ordinary adoption marker. The detached reader checks protected history and authority before, after apply and after repeat, actual ready jobs and authenticated CSV readback, worker collection and isolated teardown.

Native adopted trial `1100380b-2c7c-400e-b28b-19f0c84772d6` passed the detached audit. PostgreSQL recorded `applied` followed by `already_applied`. The authorized CSVs matched their private Storage objects byte for byte and both objects used `text/csv`. The fresh adopted candidate has task lock `sha256:068ffaed2815c423fd92d4b05189e8ea21f9638dd72e793ef33c08c41035ad9b`. The complete Oracle and nop vectors are still pending the remaining native controls. [Detached adopted audit](../../../../reports/v2/tenantcloud-submitted-migration-native-adopted-v21-01.json)

```bash
run=.local/v2/tenantcloud-submitted-migration-native-adopted-v21-01
"$py" -B "$tools/run_native_replay.py" "$sha" "$result" "$result-cleanup.json" "$result-admitted.json" "$replay" "$replay_pin" "$run"
"$py" -B "$tools/audit_native_replay.py" "$sha" "$result" "$result-cleanup.json" "$result-admitted.json" "$replay" "$replay_pin" "$run" "$run-audit.json"
```
