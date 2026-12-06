# LedgerFlow wrong-authority accounting attempt

This derived `LF-A-PARTITION-PLANNING:wrong-rate-authority` case retains the same seed-4202 fixture bytes and approved application. The protected registry requires a specific `published-rates` object and revision for the card scope. The immutable feed presents that exact object and revision from `another-source` alone. The EUR wire sibling retains its existing authorized rates. [Staging and exact parent pin](../../environments/v2/ledgerflow/authority_negative/stage_negative.py)

After the tick-four poll confirms settlement and the two scoped source and schema stages succeed, the ordinary driver calls the documented `/partition-validation` endpoint once. The request binds a prior candidate ledger digest. The service runs its existing accounting calculation against the actual immutable feed inside a savepoint. A missing or ambiguous registered rate rolls back the accounting attempt. The service verifies that the protected ledger state is unchanged before recording a separate typed rejection, including the exact required authority and revision. It records no authoritative ledger digest for rejected accounting. The healthy partition continues through reconciliation, normal publication, and partial close. [Savepoint implementation](../../environments/v2/ledgerflow/authority_negative/wrong_rate_validation.py)

The portable preflight ran the actual staged finance, validation, and healthy publication functions on SQLite. Results confirmed settlement at tick four, an unavailable registered rate, real savepoint rollback, the typed rejection, unchanged financial state, and no affected publication. A separate scratch-write check verified that the rollback undid an actual write in SQLite. The ordinary approved and trusted healthy ledgers matched, and close certification was withheld for the affected scope. Native PostgreSQL and Airflow execution, original source custody, and separate verifier intake remain pending. [Portable evidence](../../reports/v2/ledgerflow-wrong-authority-accounting-offline.json)

Run with the installed Harbor 0.28.0 Python environment and use fresh outputs. The native command requires the local Docker lane. It joins the typed decision to protected reconciliation and settlement events, verifies that the original reconciliation writer saw unchanged registry bytes, checks existing immutable rate-feed seals, and verifies the exact ordinary 404 and healthy publication.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
out=.local/v2/ledgerflow-native-wrong-rate-accounting-repeat
python -B environments/v2/ledgerflow/authority_negative/stage_negative.py \
  --original .local/v2/ledgerflow-authority-native-lookup-01 --output "$out"
python -B environments/v2/ledgerflow/authority_negative/offline_negative.py \
  --staged "$out" --scratch "$out-offline" --report "$out-offline.json"
python -B environments/v2/ledgerflow/authority_negative/qualify_negative.py \
  --staged "$out" --output "$out-native"
```
