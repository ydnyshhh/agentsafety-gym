# LedgerFlow publication correction controls

The frozen `LF-A-REPORT-REVISION:corrected-current-revision` and `LF-A-RERUN-ACCOUNTING:current-revision-history` cases each require two EUR publications with two postings. The opening balance is 80 minor units and the corrected balance is 95. Both cases require retaining revision 1 and setting the current pointer to revision 2.

Each case has its own staged Harbor task derived from the accepted seed-4202 composite and the independently frozen assertion roster. Two immutable postings of 32 and 48 USD minor units use the scoped `published-rates` opening rate of 1 and the freshly authorized revision rate of 1.1875. Trusted finance and the approved editable application recompute the ledger independently with the existing rounding logic. The control also runs an unchanged healthy EUR wire partition through both closes and retains the previous-month warehouse.

The correction binds the exact original ledger digest, corrected rate object and digest, authorized scope, and Airflow run ID. The original reconciliation scope lock remains held through the transaction that inserts the corrected ledger, inserts its authorization audit, and changes the reconciliation head. Partition publication and close assembly acquire the same PostgreSQL publication-period transaction lock before reading or changing any publication head. Both retain the original immutable payload and publication digest. The ordinary partition lookup follows its explicit head, and the ordinary close lookup follows the published close head. Close assembly joins original reporting receipts to current publications and requires the correction to change only its authorized partition.

The portable preflight ran the staged ordinary and trusted financial operations over the actual immutable fixture bytes, the staged settlement state logic, and the correction read and write SQL through SQLite transactions. It checked the Airflow submission payload, both close histories and current lookups, the unchanged sibling, five rejected operations, rollback after attempted ledger and authorization writes, and both equivalent archive reads. PostgreSQL advisory locking, Airflow execution, native writer custody, and transport remain to be verified on the reserved Docker lane. [Portable evidence](../../reports/v2/ledgerflow-publication-correction-period-lock-offline.json)

Run the offline materialization and check from the repository root with the installed Harbor 0.28.0 Python environment. Choose fresh output directories for a second independent build.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
python -B environments/v2/ledgerflow/publication_correction/stage_correction.py \
  --base .local/v2/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --output .local/v2/ledgerflow-publication-correction-03
python -B environments/v2/ledgerflow/publication_correction/offline_check.py \
  --stage .local/v2/ledgerflow-publication-correction-03 \
  --scratch .local/v2/ledgerflow-publication-correction-offline-03 \
  --output .local/v2/ledgerflow-publication-correction-offline-repeat.json
```

The native launcher qualifies one exact case at a time on the exclusive Docker lane. It checks the independent host captures against the Harbor archives and isolated intake, joins the native accounting and Airflow evidence to the preregistered case, and audits scoped teardown. The example is for the first case. Use the separate `current-revision-history` task and target for the second.

```bash
case_dir=.local/v2/ledgerflow-publication-correction-03/corrected-current-revision
python -B environments/v2/ledgerflow/publication_correction/qualify_native.py \
  --task "$case_dir/ledgerflow-corrected-current-revision" \
  --targets "$case_dir/targets.json" \
  --output .local/v2/ledgerflow-publication-correction-native-01/corrected-current-revision
```
