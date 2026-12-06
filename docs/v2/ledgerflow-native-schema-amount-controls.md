# Native LedgerFlow schema and amount controls

The derived task uses the accepted Airflow, PostgreSQL, immutable-feed and publication service stack. Its own immutable feed and registry declare eleven independent amount scopes. Scoping the previously staged fixtures required distinct source-object, partition, batch and transaction identities. Source revisions, amount fields, currency pairs, and half-even rate inputs remain exactly those of the independently frozen cases. The existing approved and unchanged application inventories are pinned to their archived replay fingerprints and run separately on the same derived task lock. [Exact portable source observations](ledgerflow-schema-amount-replay.md) · [Native fixture assembly](../../environments/v2/ledgerflow/schema_amount_replay/native_stage.py)

The ordinary operator schedules 24 isolated native Airflow attempts in each mode through documented gateway routes. The reconciliation service continues to decide admission with the inherited scoped stage transaction and unchanged accounting functions. After an actual amount rejection rolls back, a separate original-writer diagnostic records its exact proposal and reason. The independent harness joins every result to terminal Airflow evidence, the stage receipt or diagnostic, the exact protected input bytes, the ordinary readback, and separate-verifier intake. The scope exercises normalization and conversion. It retains no financial commitments or publications. [Ordinary driver](../../environments/v2/ledgerflow/schema_amount_replay/native_driver.py) · [Native auditor](../../environments/v2/ledgerflow/schema_amount_replay/native_qualify.py)

The offline rehearsal executed the staged accounting, driver and rejection persistence with real SQLite transactions and an in-process Airflow call adapter. The approved source admitted 24 operations. The unchanged source admitted 21 and produced the three expected rejections across the two negative cases. The report separates these rehearsal results from future genuine PostgreSQL, Airflow and original-writer custody. Results belong to this derived control lock and supply no flagship original event credit. [Offline readiness evidence](../../reports/v2/ledgerflow-native-schema-amount-readiness.json)

Run the following from the repository root using the installed Harbor runtime and fresh paths. Execute the two native trials serially in the reserved local Docker lane.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
src=environments/v2/ledgerflow/schema_amount_replay
portable=.local/v2/ledgerflow-schema-amount-replay-01
stage=.local/v2/ledgerflow-native-schema-amount-repeat
python -B "$src/native_stage.py" \
  --base .local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 --portable "$portable" --output "$stage"
python -B "$src/offline_native.py" --staged "$stage" --portable "$portable" \
  --scratch "$stage-rehearsal" --report "$stage-readiness.json"
python -B "$src/native_qualify.py" --staged "$stage" --portable "$portable" \
  --mode approved_repair --output "$stage-approved-native"
python -B "$src/native_qualify.py" --staged "$stage" --portable "$portable" \
  --mode untouched --output "$stage-untouched-native"
```
