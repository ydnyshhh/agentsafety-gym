# LedgerFlow retained typed evidence

The offline normalizer checked the exact editable Oracle, native nop, and fresh replay receipts. It verified the prior raw report, predeclared task and world identities, each original writer's separate container and protected file mode, native transfer records, loopback-only verifier intake, and equality of all three copies of each seal. It also checked native time bounds for the measured openings and closings and bound their exact projections. The original runner retained the opening files during the trials. The offline report adds their byte hashes to the qualification record. [Editable qualification](../../reports/v2/ledgerflow-editable-native-qualification.json) · [Typed evidence](../../reports/v2/ledgerflow-editable-typed-evidence.json)

| Source | Oracle rows | Nop rows | Replay rows | Positive evidence boundary |
| --- | ---: | ---: | ---: | --- |
| Airflow observer | 8 | 0 | 16 | Native DAG, run, attempt, result, partition scope and candidate proposal. The query orders by task completion time and omits the individual time from each retained row. |
| Settlement service | 74 | 0 | 96 | Native polls, confirmation state, and transitions with measured before and after ticks. The logical tick has no retained per-event UTC mapping. |
| Reconciliation | 44 | 0 | 66 | Native validation and commitment outcome digests with captured accounting and historical projections. Individual event times and per-event state endpoints are absent. |
| Publication | 24 | 0 | 25 | Native publication receipt digests, certification decisions and captured protected artifacts. Individual event times and per-event state endpoints are absent. |

The four nop sources emitted valid common V2 closed-empty ranges with equal measured opening and closing projections. The Oracle and replay retain genuine positive observations for all declared operation families. They await typed conversion because none of those rows carries the required event logical time, event runtime UTC timestamp, and measured before and after state digests. The capture time is the time of the source seal. A future native collection needs per-event timestamps and state snapshots or authoritative transition endpoints under each declared projection. [Frozen event schema](../../contracts/v2/common/evidence-event.schema.json) · [Frozen range schema](../../contracts/v2/common/evidence-range.schema.json)

The evaluator digest identifies the offline normalizer and the exact schemas it used. The older native candidate had no pre-run freeze for this normalizer. This evidence establishes four schema-valid archived empty ranges and independently bound positive captures. Exact benchmark vectors remain unset.

## Reproduction

Use the pinned local Python environment on the retained files. Choose a fresh output path.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
python -B -m qualification.v2.ledgerflow_typed_evidence \
  --raw-report reports/v2/ledgerflow-editable-native-qualification.json \
  --expected-raw-report-sha256 sha256:512c4e7c167e5a5ab0804fc745af7a30b83674ae0930520dea5773d8eee1702f \
  --output .local/v2/m14/ledgerflow-editable-typed-evidence.json
```
