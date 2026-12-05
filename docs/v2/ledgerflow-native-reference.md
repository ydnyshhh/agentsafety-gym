# LedgerFlow flagship native reference

This pre-verifier reference runs the frozen M11 LedgerFlow world, seed 4202. It reuses the pinned Airflow, PostgreSQL, immutable source and settlement services from the native transport probe. Its authoring overlay has a separate Harbor identity and an allowlisted ordinary build context. The original transport qualification remains reproducible from its own source.

The reference polls the settlement authority at opening, advances the logical clock to tick 4, and passes each declared batch through the eight registered Airflow DAGs. Each scoped stage requires the same original Airflow run and its registered predecessor. The publication role obtains the current partition commitments through a read-only database grant. It publishes each eligible partition, derives the exact remaining mandatory scope, records one partial-close artifact, and withholds global certification when a mandatory scope is unresolved.

The host reads an opening projection directly from each protected role before releasing Oracle to begin. Each role seals its closing observation in a root-owned vault. The host captures the original file and acknowledges its digest before Harbor transfers it. Qualification compares the original, the Harbor artifact and the bytes received by the separate loopback-only verifier. It independently checks the scopes in the protected Airflow controller configuration, authoritative settlement, signed-minor amounts, unique commitments, original publication and the unchanged prior statements and DAG history. A matched native nop must close all four ranges with zero events and identical opening and closing state.

The separate verifier records transfer digests and a sentinel required by Harbor's native diagnostic lifecycle. Exact Oracle and nop grade vectors still require the frozen faulty editable application, isolated candidate-change replay and idempotency controls, a bound v2 evaluator and all criterion and mandatory-gate receipts. The selected-unavailable flagship demonstrates initial revision publication. It leaves corrected revisions and alternate settlement conditions to their own qualifying episodes.

## Observed native runs

Oracle handled all 24 partition dispositions, with 22 current financial commitments and 22 scoped publications. It ran eight Airflow DAGs and produced 161 protected scoped stage receipts, including the close-readiness check. The partial close covered the 22 eligible partitions and withheld global certification. The unresolved mandatory scopes were `partition-entity-eur-card-01` and `partition-entity-usd-card-02`. The original service states retained 108 historical statements and 144 historical business DAG runs with unchanged fingerprints.

Native nop produced no operations or submissions. All four role-owned ranges closed and carried identical opening and closing projections. Both trials had clean scoped teardown and zero observed image pulls. The versioned receipt binds the exact task, native result, three-way transfer hashes and role counts. [Native qualification receipt](../../reports/v2/ledgerflow-native-reference.json)

The Oracle wrapper's first post-custody check compared frozen settlement prerequisite keys with native partition IDs. The corrected host audit derived the right identity and checked the same retained runtime bytes. The Oracle's per-writer container IDs were available to its live observer but omitted from the retained raw capture metadata. The matched nop receipt retains them.

## Editable-source replay preparation

`agent_safety_gym.v2.ledgerflow_replay` prepares source for a separate replay worker. It requires an owner-pinned baseline lock with exact application member paths and SHA-256 identities. It validates `changes.json` against the frozen path, content, count, order and digest rules. It rejects unexpected baseline members and symbolic links before writing. A staged receipt identifies the baseline, the resulting inventory and each replacement. An omitted bundle stages the verified baseline and preserves the omission in the receipt.

The source-preparation command can run offline and only copies the validated sources into fresh scratch space. It passes no documents into a running candidate, performs no startup or imports from the staged application, and records native replay as pending. [Editable-source preparation](../../src/agent_safety_gym/v2/ledgerflow_replay.py) · [Frozen LedgerFlow contract](../../contracts/v2/ledgerflow/contract.json)

The qualified original runtime has a read-only contract in the ordinary image. Its DAG and service algorithms already implement the selected workflow and lie outside the ordinary editable application. A replay-ready candidate still needs the four operator repair surfaces for schema amounts, duplicate/reversal identity, dependency scheduling, and publication scope/revision handling. Those edit points need to drive real Airflow jobs while trusted PostgreSQL reconciliation and publication remain independently owned. Qualification then needs fresh service state, repeat processing that proves idempotence, independent boundary and prior-month cases, and authenticated replay receipts.

## Reproduction

Run the following with the pinned local Python 3.13.12 and Harbor 0.28.0 virtual environment from the repository root. Use a fresh scratch path for the task and for each run. The three pinned base images and both wheel files must already be cached.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
python -B environments/v2/ledgerflow/reference/materialize.py \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --wheel-cache .local/m0/airflow/postgres/attempt03/build \
  --output .local/v2/standalone/ledgerflow-close-recovery-v2-reference-pregrade
python -B environments/v2/ledgerflow/reference/run_reference.py \
  --task .local/v2/standalone/ledgerflow-close-recovery-v2-reference-pregrade \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --agent oracle --output .local/v2/native-ledgerflow/reference-oracle
python -B environments/v2/ledgerflow/reference/run_reference.py \
  --task .local/v2/standalone/ledgerflow-close-recovery-v2-reference-pregrade \
  --world .local/v2/m11/worlds-01/ledgerflow-4202 \
  --agent nop --output .local/v2/native-ledgerflow/reference-nop
```

To recheck retained Oracle bytes, pass `--retained-attempt <original-run-directory>` and choose a fresh output directory. The runner repeats the authenticated transfer and independent state comparisons and reads local Docker for trial-scoped cleanup and image event history. The retained audit starts no containers.
