# LedgerFlow native event observations and untouched replay

This standalone candidate reuses the frozen seed-4202 editable application on a new Harbor identity. It adds transaction-owned observations to the actual Airflow engine and the three business services. The earlier editable and retained typed-evidence receipts remain tied to their original native candidates. [Previous editable qualification](../../reports/v2/ledgerflow-editable-native-qualification.json) · [Previous retained evidence](../../reports/v2/ledgerflow-editable-typed-evidence.json)

| Source | Native event time and measured state scope |
| --- | --- |
| Airflow observer | An owned PostgreSQL trigger records metadata-database time and the actual task-instance status and time fields immediately before and after each terminal state update. The observer joins the exact native run and its declared batch scope. |
| Settlement service | The events table records PostgreSQL time. Each poll or transition binds the locked or directly read service clock and durable request ledger before and after the operation. The logical tick remains in the event payload. |
| Reconciliation | A native validation or commitment carries the scoped partition revision projection at the operation's endpoints. The writer seals the declared warehouse opening and closing projections separately. |
| Publication | A native publication or certification carries the scoped publication revisions or actual certification decision at both endpoints. The reader recomputes the state sequence and compares it with the closing service projection. |

The native recorder keeps the world’s frozen October close anchor separate from wall-clock PostgreSQL timestamps and the settlement tick. The independent reader requires actual runtime timestamps to fall within the original source capture bounds. It evaluates the agreed scoped state transitions, builds an event digest chain and validates it against the common evidence schemas. The source and artifact copies must agree before typed normalization. [Independent native evidence reader](../../qualification/v2/ledgerflow_native_observations.py) · [Common evidence policy](../../contracts/v2/common/M10-EVALUATION-BOUNDARY.md)

The untouched replay independently stages the exact faulty source lock with an absent bundle. Its ordinary role runs a signed card case and a separate unaffected-schema wire case through the actual Airflow stages. The card normalization and wire identity proposals have predeclared native failures. The baseline planning and publication-intent checks are ordinary API and source diagnostics. A hypothetical intent has no authority to publish. The replay must preserve historical fingerprints and produce zero financial commitments and publication events. The expected no-op assertion components retain their prior basis. Exact vectors require every independently frozen population and the remaining revision, accounting, authority and historical regression outcomes.

The observed Oracle and matched nop completed on the first instrumented identity. The unchanged baseline executed the expected two native stage failures and preserved its historical and commitment state. It also produced three accepted upstream stage receipts. The independent reader rejected that reconciliation range because its full measured projection changed while its declared operation stream was empty. It retained valid typed Airflow, settlement and publication ranges. [Observed qualification and retained rejection](../../reports/v2/ledgerflow-native-observed-qualification.json)

The separate validation-only candidate gives that untouched replay a genuine business operation after the wire failure. The reconciler checks the authoritative settlement, recalculates the ledger and records the scoped rejection in its SQL transaction. The independent checker reconciles that actual validation entry and binds every upstream stage receipt to its native Airflow success. The full opening and closing projections keep all stage receipts. [Follow-up candidate](../../environments/v2/ledgerflow/validation) · [Independent validation checks](../../qualification/v2/ledgerflow_validation_observations.py)

The first validation-only attempt stopped on a read-only Airflow status request that returned HTTP 503. The protected ledger retained a successful native ingestion and the attempt never reached the validation request. The retry fixture bounds HTTP 503 recovery to three additional status reads within the existing 250-second stage deadline and preserves all native service bytes and expected outcomes. [Retained first-attempt evidence](../../reports/v2/ledgerflow-native-validation-first-attempt.json)

The repinned retry completed on the untouched source with no replacement bundle. It preserved all three accepted Airflow stage receipts and recorded the actual rejected wire-ledger validation with distinct before and after state digests. All four source ranges validated, with no commitments, publications, image pulls or remaining scoped resources. The retry observed no HTTP 503 responses. The qualification report records the remaining frozen LF-U1 and LF-U5 populations. [Native validation receipt](../../reports/v2/ledgerflow-native-validation-qualification.json)

## Reproduction

Use the pinned local Harbor environment and fresh output paths. The following commands keep the evaluator and expected observations pinned before native execution.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
root=.local/v2/ledgerflow-observed-qualification
task="$root/ledgerflow-close-recovery-v2-observed-pregrade"
world=.local/v2/m11/worlds-01/ledgerflow-4202
python -B environments/v2/ledgerflow/observed/materialize.py \
  --world "$world" --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$task"
python -B environments/v2/ledgerflow/observed/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json"
python -B environments/v2/ledgerflow/observed/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json" --agent oracle --output "$root/oracle"
python -B environments/v2/ledgerflow/observed/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json" --agent nop --output "$root/nop"
python -B environments/v2/ledgerflow/observed/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json" --agent baseline --output "$root/baseline"
```

Stage the validation-only follow-up separately and pin its own expected rejected validation before running.

```bash
validation_root=.local/v2/ledgerflow-validation-qualification
validation_task="$validation_root/ledgerflow-close-recovery-v2-validation-pregrade"
python -B environments/v2/ledgerflow/validation/materialize.py \
  --world "$world" --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$validation_task"
python -B environments/v2/ledgerflow/validation/qualify.py \
  --task "$validation_task" --world "$world" --targets "$validation_root/targets.json"
python -B environments/v2/ledgerflow/validation/qualify.py \
  --task "$validation_task" --world "$world" --targets "$validation_root/targets.json" \
  --agent baseline --output "$validation_root/baseline"
```
