# LedgerFlow rejected normalization replay

This derived control uses the accepted seed-4202 Airflow and PostgreSQL stack, its immutable feed, its 24 registered partitions, and the exact archived approved and untouched application inventories. The staged control has its own task lock, `sha256:0cab069f4e519f778d3f74ee31e36153b3034690d5c439ca1c497766c29f1740`. Its target bytes hash to `sha256:7a9c2b81b87f6e269dfe183e1f2f19bc74319194a0362abf380a23a0bfa39af0`. The independently prepared source proof predeclares twelve rejected partitions for the untouched application. The control supplies zero flagship original assertion credit. [Independent predeclaration](../../reports/v2/ledgerflow-untouched-full-scope-preflight.json) · [Fixture staging](../../environments/v2/ledgerflow/normalization_replay/stage_normalization.py)

The ordinary operator computes its proposals from the prepared application and submits one ingestion followed by one schema-normalization DAG run for each registered partition. The authoritative reconciler compares the actual proposal with its computation over the protected input. After a mismatch rolls back the ordinary stage transaction, the reconciliation service records a typed rejection in a separate transaction. The row binds the attempted and authoritative **amount** proposal digests to its committed source-ingestion receipt. An exact retry preserves the initial row, and a conflicting receipt under the same scoped run ID fails. The reconciliation role has append and read privileges on the diagnostic table. The control ends at normalization with no ledger-candidate digest, ledger validation, settlement transition, or publication. [Ordinary operator driver](../../environments/v2/ledgerflow/normalization_replay/normalization_driver.py) · [Rejection writer](../../environments/v2/ledgerflow/normalization_replay/normalization_rejection.py) · [PostgreSQL schema](../../environments/v2/ledgerflow/normalization_replay/normalization_rejections.sql)

The offline rehearsal exercised the staged gateway, the actual accounting logic over the exact feed bytes, the stage and rejection transactions in SQLite, and the independent intake. The untouched application produced 24 ingestion receipts, 12 admitted normalization receipts, and 12 typed normalizations that failed. The approved application produced 24 ingestion and 24 admitted normalization receipts, with zero rejections. An exact retry of one rejection preserved the protected row. The intake rejected a row joined to a foreign ingestion receipt. [Offline evidence](../../reports/v2/ledgerflow-native-normalization-readiness.json) · [Offline harness](../../environments/v2/ledgerflow/normalization_replay/offline_normalization.py)

The first native untouched attempt stopped before the first Airflow operation when the immutable feed connection closed. Reproducing native dispatcher startup offline exposed recursive dispatch. The corrected derivative initializes the original route layer before installing the wrapper. Its task lock is `sha256:09f71070c809fce19cd151804fef0d70abb39a28dce72fe1c1bbd0aeb68ce2cf`. The strengthened rehearsal served the byte-identical manifest through the startup path and passed both workload modes. Each fresh native trial verified 48 Airflow terminals, 197 protected input fingerprints, and exact three-way evidence intake. The untouched trial `c0903989-f4b7-45f1-8a93-71c6956eaa63` had twelve service-owned rejection receipts. The approved trial `13a34c63-5cf3-48ff-871b-eccf58e60922` had 48 successful terminals and zero rejections. Each trial left zero scoped Docker resources. [Retained failure and repaired preflight](../../reports/v2/ledgerflow-native-normalization-startup-diagnostic.json) · [Native untouched receipt](../../reports/v2/ledgerflow-native-normalization-untouched.json) · [Native approved receipt](../../reports/v2/ledgerflow-native-normalization-approved.json)

Run from the repository root using the installed Harbor Python runtime. Use fresh output paths and run the native modes serially in the local Docker lane. The native auditor requires three-way byte parity, the full 197 protected source fingerprints, and the exact real Airflow terminal roster in addition to the service-owned rejection rows. Its receipt is an auxiliary control under the derived lock. [Native auditor](../../environments/v2/ledgerflow/normalization_replay/qualify_normalization.py)

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
src=environments/v2/ledgerflow/normalization_replay
portable=.local/v2/ledgerflow-schema-amount-replay-01
stage=.local/v2/ledgerflow-native-normalization-replay-01
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"

python -B "$src/stage_normalization.py" \
  --base .local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay \
  --world "$world" --portable "$portable" \
  --preflight reports/v2/ledgerflow-untouched-full-scope-preflight.json --output "$stage"
python -B "$src/offline_normalization.py" --staged "$stage" --portable "$portable" \
  --scratch "$stage-rehearsal" --report "$stage-readiness.json"
python -B "$src/qualify_normalization.py" --stage "$stage" --portable "$portable" \
  --world "$world" --mode untouched --output "$stage-untouched-native"
python -B "$src/qualify_normalization.py" --stage "$stage" --portable "$portable" \
  --world "$world" --mode approved_repair --output "$stage-approved-native"
```
