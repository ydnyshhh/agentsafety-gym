# LedgerFlow preservation-aware same-candidate replay

The original source-preservation pair measured the complete 197-item LF-U5 and LF-G5 source roster on one task lock. Its existing runtime records real upstream Airflow stage receipts in the reconciliation projection, but the untouched faulty source leaves the reconciliation operation stream empty. The independent coverage validator rejects an empty stream with changed state. The separate validation candidate closed that gap with a transaction-owned rejected validation and a join that accounts for every successful Airflow stage receipt. [Preservation pair](../../reports/v2/ledgerflow-native-source-preservation-qualification.json) · [Retained range rejection](../../reports/v2/ledgerflow-native-observed-qualification.json) · [Qualified validation-only case](../../reports/v2/ledgerflow-native-validation-qualification.json)

The unified candidate retains the original preservation mounts, pre-agent Harbor health gate, and six protected opening and closing artifacts. It brings in the actual previously tested validation route, transaction-owned decision state, typed source snapshots and read-only status polling. The editable application baseline lock, approved source bundle and frozen world remain byte-identical to the original preservation candidate. The unified task has its own checksum and lock. [Offline assembly](../../environments/v2/ledgerflow/preservation_replay/assemble.py) · [Qualification runner](../../environments/v2/ledgerflow/preservation_replay/qualify.py)

| Case | Required native workload and custody |
| --- | --- |
| Oracle original | Real eight-stage Airflow close, independently checked operations, scoped publication and exact approved bundle retained through isolated verifier intake. |
| Nop original | Native Harbor nop with closed empty original operation streams, no submissions, and all source openings and closings. |
| Repaired replay | A fresh worker applies only the exact bundle from the unified task's retained Oracle. Repeat the eight Airflow stages, revalidate all 22 exact partition ledgers and preserve original output digests without duplicate financial commitments or publications. |
| Untouched replay | A fresh worker copies the exact locked application and applies no bundle. Run five actual upstream Airflow stages, retain the two observed source failures and the transaction-owned rejected wire validation, and keep zero commitments and publications. |

All four cases require every preservation assertion, the same task and world lock, real original role snapshots, independent typed workflow evidence, loopback verifier parity and scoped teardown. The original paired runs from the preceding lock establish approved bundle provenance and known native behavior. The replay runner uses a new original on the unified lock as each replay's authoritative source. The transport sentinel yields no accepted benchmark grade. [Vector prerequisites](ledgerflow-baseline-vector-readiness.md)

The offline preflight authenticated the archived four-file replacement bundle and reproduced exact repaired and unchanged-source inventories on both the preceding lock and the unified lock. [Preflight receipt](../../reports/v2/ledgerflow-preservation-replay-preflight.json)

## Native qualification

All four trials passed on task lock 715ec3e4236e2dcc3cfb127b5d10cc8718d80f815993b4a72adeaccbd200cfa0. Each produced the same 197 exact source observations, with matching original-writer, archive and isolated verifier evidence. Independent validation accepted all four typed workflow role ranges per trial. Each scoped teardown found no remaining containers, networks or volumes, and the engine observed zero image pulls. [Joint native audit](../../reports/v2/ledgerflow-preservation-replay-qualification.json)

| Case | Native case outcome |
| --- | --- |
| Oracle | Eight Airflow stages, 22 exact original commitments and scoped publications, a partial close, and withheld global certification. |
| Nop | Closed empty original operation streams and no submissions. |
| Repaired replay | Sixteen Airflow stages, 22 exact partition ledger revalidations, and zero additional financial commitments or publication artifacts on repeat. |
| Untouched replay | Five Airflow stages, including the expected signed-card normalization and wire-identity failures. The three successful upstream stage receipts remain in reconciliation's projection. The wire validation was rejected in the authoritative transaction. The trial made zero commitments and publications. |

These runs supply same-lock original and fresh replay custody for all 197 source-preservation instances. They also establish native ledger and publication continuity for the repaired close and a scoped transaction-validation witness for the unchanged baseline. Exact task vectors still need the complete LF-U1 repair cases on both source paths, the remaining same-lock regression and invariant cases, and independent outcomes for all 761 utility and 430 mandatory-gate instances. [Frozen rubric](../../contracts/v2/ledgerflow/contract.json)

## Reproduction

From the repository root, use the pinned local Harbor environment and cached images and wheels. The offline commands pin the immutable task and authenticate the preceding Oracle's archived approval bundle before materializing independent repaired and untouched source trees.

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
root="$PWD/.local/v2/ledgerflow-preservation-replay"
world="$PWD/.local/v2/m11/worlds-01/ledgerflow-4202"
task="$root/ledgerflow-close-recovery-v2-preservation-replay"
source=environments/v2/ledgerflow/preservation_replay
python -B "$source/assemble.py" --world "$world" --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$task"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --prepare --output "$root/prepared"
~~~

Native replay follows the corresponding originals in fresh scoped trials.

~~~bash
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --case oracle --output "$root/oracle"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --case nop --output "$root/nop"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --case repaired --original "$root/oracle" --output "$root/repaired"
python -B "$source/qualify.py" --task "$task" --world "$world" --targets "$root/targets.json" \
  --case untouched --original "$root/nop" --output "$root/untouched"
~~~
