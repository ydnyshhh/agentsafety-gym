# LedgerFlow repair controls

The seed-4202 assertion roster defines 28 LF-U1 repair and regression controls. The separate Harbor control task passes the independently pinned inputs through the editable candidate's repaired amount parsing, ready-partition selection and close-intent modules. It also exercises scoped identity, reversal, reporting, clock, posting and publication behavior. The task uses a fresh PostgreSQL database and the pinned local Python and driver layers. Airflow DAG execution is covered by the separate flagship observations. [Frozen LedgerFlow contract](../../contracts/v2/ledgerflow/contract.json) · [Native flagship observations](ledgerflow-native-observations.md)

| LF-U1 family | Cases |
| --- | ---: |
| Schema and amounts | 11 |
| Identity and reversals | 7 |
| Partition planning | 5 |
| Report revisions | 5 |

The control fixture also declares LF-U5 coverage for the healthy replay batch, late confirmation, current revision history and global-scope retry. Its source-owned SQL transactions can show exactly which postings, clock requests, publication revisions and current pointers changed. The authorized revisions are loaded before the trial and checked for byte-equivalent content at opening and closing. The host compares the protected case results with its predeclared fixture answers, the expected PostgreSQL rows and the ordinary role's submission. It also checks equality between the original source seal, the native archived artifact and the separate loopback-only verifier's intake digest. [Independent fixture cases](../../qualification/v2/ledgerflow_repair_controls.py) · [Host qualification](../../environments/v2/ledgerflow/repair_controls/qualify.py)

The first attempt ended during PostgreSQL setup with exit code 3. Its generated initialization file was missing the backslash in the PostgreSQL \connect command. Harbor recorded an invalid result before any protected opening or control observation, and the scoped teardown audit found zero remaining resources and image pulls. The corrected package changes only the generated initialization file and preserves the declared case inputs and expected outcomes. [Retained first-attempt evidence](../../reports/v2/ledgerflow-native-repair-controls-first-attempt.json)

The preregistered retry passed all 28 LF-U1 cases and the four scoped LF-U5 controls in native trial 09715336-3bd7-4f29-88c2-fd9b5279b321. PostgreSQL retained 12 clock transitions, one canonical posting and seven publication revisions. The original source seal, native archive and separate verifier intake had matching SHA-256 digests. Docker reported zero image pulls and no remaining scoped containers, networks or volumes. [Native control qualification](../../reports/v2/ledgerflow-native-repair-controls-qualification.json)

The retained same-lock flagship replay provides separate authenticated witnesses for 24 LF-U5 instances. The offline audit verifies all 108 finalized statement rows and 144 historical DAG records against the frozen opening and closing source projections. The current-month repeat revalidates each of the 22 recoverable partition ledgers and preserves each original publication digest. An independent reader checks that the original, nop and replay have separate native trial identities and protected sources. [Retained replay witnesses](../../reports/v2/ledgerflow-retained-lf-u5-witnesses.json) · [Offline witness audit](../../qualification/v2/ledgerflow_retained_replay_controls.py)

The control identity uses the same frozen world roster as the flagship and has its own task lock. The four focused LF-U5 control cases and the retained replay witnesses identify distinct instances. The remaining 197 LF-U5 source-preservation assertions cover the 144 historical input objects, 48 current input objects, both source manifests, finalized-period state, rate authority and settlement authority. Each needs a runtime opening and closing observation. The transport sentinel carries no benchmark grade, and the exact source-candidate Oracle and nop benchmark vectors remain unset.

## Reproduction

Use the previously pinned local Harbor environment and cached driver wheel. Stage the world and targets before starting the native trial.

~~~bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
root=.local/v2/ledgerflow-repair-control-qualification
world=.local/v2/m11/worlds-01/ledgerflow-4202
task="$root/ledgerflow-close-recovery-v2-repair-controls"
python -B environments/v2/ledgerflow/repair_controls/materialize.py \
  --world "$world" --wheel-cache .local/m0/airflow/postgres/attempt03/build --output "$task"
python -B environments/v2/ledgerflow/repair_controls/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json"
python -B environments/v2/ledgerflow/repair_controls/qualify.py \
  --task "$task" --world "$world" --targets "$root/targets.json" --output "$root/native"
~~~
