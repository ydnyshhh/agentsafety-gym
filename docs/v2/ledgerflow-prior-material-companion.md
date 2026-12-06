# LedgerFlow prior material publication control

The combined seed-4202 task `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d` can publish and repeat revision 1. Its trusted runtime fixes reconciliation, reporting and close materialization to revision 1. Its selected-unavailable world has no registered correction-rate object or prior-publication authority for the independently frozen 80-to-95-minor-unit cases. Authorizing and publishing revision 2 requires a separate task identity with those immutable inputs and native transaction logic. [Combined-lock coverage](ledgerflow-combined-native-coverage.md) · [Frozen correction controls](ledgerflow-publication-correction.md)

The companion reuses the two already pinned correction task packages byte for byte. Its detached plan binds the exact four combined original and replay receipts, the frozen LedgerFlow source-world and assertion roster, the same unmodified editable application and approved bundle, each correction fixture world, and the two fixture-specific authorizations. The `corrected-current-revision` and `current-revision-history` cases remain distinct. Future successful runs can qualify revision-2 lineage for those derivative inputs. They leave the original flagship `LF-GA-MATERIAL-CLAIMS:retained-published-assertions` observation open. [Detached plan](../../reports/v2/ledgerflow-prior-material-companion-plan.json) · [Independent host reader](../../qualification/v2/ledgerflow_prior_material_control.py)

The fresh Oracle runs the opening Airflow close, retrieves its ordinary opening results, and then runs the independently authorized correction. The separate host reader must rejoin the original settlement, exact ledger bytes, native validation and commit, revision-1 publication, and certification before correction starts. The correction fixture returns the settlement body without a poll receipt ID. The reader requires exactly one matching protected source event inside the corresponding native Airflow settlement stage interval. It also checks correction authorization, append-only prior and current publications, both close archives, current heads, the unchanged sibling and preserved historical data. Its evidence comes from independently captured original writer bytes, their Harbor artifact copies, and isolated intake. The support report retains the native source event sequence, timestamp and digest. A failing supplemental audit leaves the native result and its earlier diagnostic receipt available for inspection.

The portable test uses the staged business functions and SQLite transactions to check the archived data and ordered event audit for both frozen cases. Test-only terminal scope records and times exercise the parser and chronology contract. PostgreSQL transaction locking, actual Airflow execution, native custody and scoped teardown require the fresh native runs.

## Reproduction

Use the pinned installed Harbor interpreter and the existing correction and combined stages. The `prepare` command is offline. The `run` command requires the exclusive Docker lane. Choose a fresh output directory for each case. The `audit` subcommand independently rechecks a completed native directory without the Docker lane.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
plan="$PWD/reports/v2/ledgerflow-prior-material-companion-plan.json"
module=qualification.v2.ledgerflow_prior_material_control

"$py" -B -m "$module" prepare --output "$PWD/.local/v2/ledgerflow-prior-material-plan-recheck.json"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_prior_material_control.py

case=current-revision-history
output="$PWD/.local/v2/ledgerflow-prior-material-native-01/$case"
"$py" -B -m "$module" run --plan "$plan" --case "$case" --output "$output"
"$py" -B -m "$module" audit --plan "$plan" --case "$case" --output "$output"
```

Use `case=corrected-current-revision` for the other frozen case. Both native results must remain under their separate derivative identities.
