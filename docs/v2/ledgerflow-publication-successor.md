# LedgerFlow publication successor

The separately versioned `ledgerflow-close-recovery-v2-publication-successor-v1` task stages the existing revision transaction implementation on the combined LedgerFlow runtime. Its task lock is `sha256:9c9516a02d1850232d2f0628c0ae5982bcd85cdde3f27da3db97ce0c5c30a3d6`, with parent `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d`. The ten changed files cover the new task name, trusted Airflow request handling, the publication writer and SQL, and source-owned observation. The checked path census preserves the entire source dataset, application, bundle, ordinary instructions and isolated diagnostic verifier. [Exact stage plan](../../reports/v2/ledgerflow-publication-successor-stage.json)

The trusted runtime catalog admits zero or one predeclared correction. An issued correction ID works only for its registered Airflow run and partition. The corrected rate must match the digest of a single registered immutable record. Before changing the reconciliation head, the trusted service checks the declared prior ledger against the original partition and close publication receipts. The shared publication-period transaction lock protects publication heads during close assembly. Current reads find the corrected head and the original revision remains in the protected publication archive. A repeated close accepts the exact original intent. A different intent fails without creating another publication event. [Authority checks](../../environments/v2/ledgerflow/publication_successor/authority.py) · [Runtime assembly](../../environments/v2/ledgerflow/publication_successor/stage.py)

The existing seed-4202 fixture has an empty authority catalog. Its ordinary request path and inputs retain the same authority. A separate portable test exercised the successor admission and the reused transaction code with the independently frozen `current-revision-history` input. It retained the original 80-minor-unit publication, admitted the authorized 95-minor-unit correction, preserved the sibling partition and prior close, and rejected a conflicting close retry. The portable test used SQLite transactions. [Frozen correction inputs](ledgerflow-prior-material-companion.md) · [Focused tests](../../tests/v2/test_ledgerflow_publication_successor.py)

A correction-enabled flagship still needs an independently approved registry entry tied to its exact partition, original run and ledger digest, a distinct corrected immutable rate record under a new fixture inventory, and fresh matched native workloads. PostgreSQL locking, Airflow operation, original evidence custody and exact benchmark vectors remain pending for the successor. The fixture-qualified 80-to-95 correction cannot establish a correction on the unchanged 4202 world.

## Offline reproduction

Use the pinned installed Harbor interpreter and a fresh local destination. The staged successor and both portable tests require no Docker use.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
"$py" -B -m environments.v2.ledgerflow.publication_successor.stage \
  --output "$PWD/.local/v2/ledgerflow-publication-successor-recheck"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_publication_successor.py
```
