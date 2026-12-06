# LedgerFlow schema and amount replay controls

The evaluator stages all eleven frozen `LF-A-SCHEMA-AMOUNTS` cases against fresh copies of the accepted LedgerFlow source. The approved path uses the exact archived Oracle edit bundle and the unchanged path uses the original editable baseline without a bundle. Both reconstructed inventories must match their earlier same-lock native replay materials. The independent fixture values come from the frozen world and the existing exact-source fixture builder. Expected values remain separate from the subprocess inputs. [Staging and replay runner](../../qualification/v2/ledgerflow_schema_amount_replay.py)

For each case, a fresh process runs the ordinary amount adapter or reporting-currency calculation over hashed compressed fixtures. The unchanged trusted LedgerFlow accounting functions independently calculate the reference value. The trusted `reference.execute_stage` function then receives the ordinary proposal and uses its real admission and prerequisite logic against a fresh SQLite stage ledger. The nine source amounts reach schema normalization, and the two half-even cases also attempt identity-resolution accounting. [Portable worker](../../environments/v2/ledgerflow/schema_amount_replay/portable_worker.py)

The approved replay matched all eleven values. The unchanged replay matched nine. It proposed `125` instead of `-125` for the negative card amount and `2` instead of `-2` for the negative half-even conversion. Both retained only the ingestion receipt. The normalizer rejected the two incorrect proposals, and the downstream negative identity-resolution request failed because it had no accepted normalization receipt. [Sha-bound portable observations](../../reports/v2/ledgerflow-schema-amount-replay-offline.json)

These are extra evaluator-owned controls on the reconstructed source bytes. The archived flagship original events remain unchanged. The accepted Compose task binds its ordinary feed and registered scopes to an immutable dataset that excludes these eleven fixtures. Native PostgreSQL/Airflow evidence requires a separate immutable fixture lock or a qualified evaluator-owned replay input surface. Both benchmark vectors remain unset.

Reproduce from the repository root with the installed Harbor 0.28.0 Python environment and fresh output paths.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
out=.local/v2/ledgerflow-schema-amount-replay-repeat
python -B -m qualification.v2.ledgerflow_schema_amount_replay stage \
  --task .local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 --output "$out"
python -B -m qualification.v2.ledgerflow_schema_amount_replay observe \
  --staged "$out" --report "$out-offline.json"
```
