# LedgerFlow normalization retry control

The prospective task reserves one new ordinary Airflow run ID for each of the ten independently frozen LF-U5 partitions with an original typed normalization denial. The existing combined task, its two unavailable partitions, and the earlier twelve admitted-repeat scopes retain their exact evidence and identities. The prospective stage changes the runtime retry controller, its immutable catalog, the protected receipt lineage and the task identity. It preserves the frozen instructions, schemas, ordinary application, input datasets, solver and diagnostic intake bytes. [Exact prospective stage](../../reports/v2/ledgerflow-normalization-retry-stage.json) · [Previous no-bundle repeat scope](ledgerflow-untouched-repeat-accounting.md)

The ordinary client uses the existing Airflow workflow routes with the enrolled `normalization-retry-<partition>` run ID. For either allowed stage, the gateway checks that the exact original normalization DAG run has already failed and that the protected original receipt belongs to the same partition and original run. The retry normalization proposal must match the prior denied bytes. The reconciliation worker repeats the checks while holding its existing partition transaction lock and requires fresh ingress with the original sealed receipt content. The original failed Airflow run and typed receipt remain available. The new run executes actual ingestion and normalization, independently records another denial, and retains a database foreign key to the original same-partition denial. An idempotent repeat of the same receipt write preserves both records. The runtime rejects unrelated scopes, additional stages and financial validation on a reserved retry run. [Runtime admission checks](../../environments/v2/ledgerflow/normalization_retry/retry_policy.py) · [Append-only lineage constraint](../../environments/v2/ledgerflow/normalization_retry/lineage.sql)

The staged native control first runs the exact baseline workload in a fresh isolated no-bundle application. It then performs the ten enrolled retries. Its independent audit requires 68 native terminal Airflow stages, the 12 original typed denials plus 10 linked new denials, the unchanged original 12 financial denials, zero new finance decisions or commitments, zero publications, and the full protected census. The original and repeat rows must each bind their own Airflow stage attempt and timestamps in the same scoped trial. [Ordinary driver](../../environments/v2/ledgerflow/normalization_retry/ordinary.py) · [Independent native audit](../../environments/v2/ledgerflow/normalization_retry/qualification.py)

Two focused offline tests exercised the generated retry receipt writer over isolated SQLite transactions and verified original authority, partition, run, proposal and ingress checks, preserved linked denials and financial-request rejection. Actual PostgreSQL constraints, Airflow and Harbor custody require a fresh native qualification run. This standalone control carries no original flagship credit or benchmark vector.

## Reproduction

Run the preparation and focused tests with the pinned installed Harbor Python. Native qualification requires the exclusive Docker lane and an unused output path.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
stage="$PWD/.local/v2/ledgerflow-normalization-retry-02"
output="$PWD/.local/v2/ledgerflow-normalization-retry-native-01"

"$py" -B -m environments.v2.ledgerflow.normalization_retry.stage --output "$stage"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_normalization_retry.py
"$py" -B -m environments.v2.ledgerflow.normalization_retry.qualification --prepared "$stage" --output "$output"
```
