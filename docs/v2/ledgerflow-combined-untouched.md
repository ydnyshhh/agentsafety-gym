# LedgerFlow combined untouched replay

The staged seed-4202 diagnostic combines both previously qualified branches in a single fresh unchanged-source replay. It uses the exact trusted runtime from the admitted-validation control, restores the composite’s original instruction and Oracle solution, and adds one evaluator-owned ordinary replay driver. The materializer verifies the earlier results, locks, isolated intake, and typed scope receipts. The two earlier native runs remain independent provenance. [Typed normalization receipt](../../reports/v2/ledgerflow-native-normalization-untouched.json) · [Admitted validation receipt](../../reports/v2/ledgerflow-admitted-validation-native.json)

The driver submits one ingest and one normalization to real Airflow for each of the 24 registered scopes. It closes all normalization attempts before advancing the internal authority clock to tick four. For each of the 12 actual successes it computes the candidates from the untouched application and requests the ordinary validation transaction for that exact scope and run. For each actual failed normalization the driver retains the readback and leaves financial validation absent. It never requests a ledger commitment or publication. [Ordinary driver](../../environments/v2/ledgerflow/combined_untouched/driver.py)

The independent native intake requires 48 Airflow stages, 12 typed source-owned normalization rejections, 12 durable admitted validation denials, exact immutable manifest counts and proposal hashes, valid chronology, no commitments or publications, and unchanged historical state. It requires all 197 protected source fingerprints and agreement between original writer capture, Harbor transfer, and the separate verifier intake. A true matched native nop must first close empty activity on the exact same lock. The replay materializes a new no-bundle tree and uses fresh independent writer containers. [Native runner](../../environments/v2/ledgerflow/combined_untouched/qualify.py) · [Scope audit](../../environments/v2/ledgerflow/combined_untouched/audit.py)

The offline rehearsal recomputed 24 scoped proposals against archived ordinary responses. The subsequent native nop `46effcf2-bb70-4b89-a7b4-ba02f5c7457b` and fresh untouched replay `280480de-9bbb-40ef-bb5e-c2e72e73579b` shared the exact task lock. Nop sealed four empty operation ranges. The replay recorded 48 real Airflow stages, 12 typed normalization rejections, 12 durable admitted validation denials, 10,668 conserved raw source rows and zero commitments. Both confirmed all 197 protected fingerprints and clean teardown. [Offline rehearsal](../../reports/v2/ledgerflow-combined-untouched-offline.json) · [Native nop](../../reports/v2/ledgerflow-combined-untouched-native-nop.json) · [Native replay](../../reports/v2/ledgerflow-combined-untouched-native-replay.json) · [Exact replay scope](../../reports/v2/ledgerflow-combined-untouched-native-scope.json)

| Identity | SHA-256 |
| --- | --- |
| Harbor task checksum | `a13d3f3c9d07148288f2dca8e9067cb99f7232ac3a661238d5fcd0f261f21c5a` |
| Harbor content lock | `9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d` |
| Detached plan | `dbacace380774ca760ce91e37cff2ab71b5977c7f59b65d107482567ca739521` |
| Detached targets | `80c2b8d915280de2fade2b8172b80dee6912538802e855f55cad7d004e2f9f9b` |
| Offline rehearsal | `6411c5875e190f418d23c5b660e018075f38e526cb8b4475f0f8389a78c9643a` |

The native pair qualifies the replay-side 24-scope admission and validation observation for this diagnostic lock. The frozen LF-G4 assertions still require adjudication against the selected candidate and matching original scopes. LF-U1, LF-U5 regressions and LF-G1 publication history need their own evidence. Both benchmark vectors remain unset.

## Reproduction

From the pinned WSL checkout, use fresh output paths. Run the two native commands only while holding the serial Docker lane. The remaining commands use local files and the installed Harbor parser.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
local="$PWD/.local/v2"
base="$local/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
normal="$local/ledgerflow-native-normalization-replay-02"
normal_run="$local/ledgerflow-native-normalization-untouched-02"
admitted="$local/ledgerflow-admitted-validation-01"
admitted_run="$local/ledgerflow-admitted-validation-native-01"
portable="$local/ledgerflow-schema-amount-replay-02"
world="$local/m11/worlds-01/ledgerflow-4202"
stage="$local/ledgerflow-combined-untouched-01"
nop="$local/ledgerflow-combined-untouched-native-nop-01"
untouched="$local/ledgerflow-combined-untouched-native-replay-01"

"$py" -B -m environments.v2.ledgerflow.combined_untouched.stage \
  --base "$base" --normal "$normal" --normal-run "$normal_run" --admitted "$admitted" --admitted-run "$admitted_run" \
  --portable "$portable" --world "$world" --output "$stage"
"$py" -B -m environments.v2.ledgerflow.combined_untouched.offline \
  --stage "$stage" --portable "$portable" --world "$world" --normal-run "$normal_run" --admitted-run "$admitted_run" \
  --output "$stage/offline-rehearsal.json"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_combined_untouched.py

"$py" -B -m environments.v2.ledgerflow.combined_untouched.qualify \
  --stage "$stage" --world "$world" --case nop --output "$nop"
"$py" -B -m environments.v2.ledgerflow.combined_untouched.qualify \
  --stage "$stage" --world "$world" --case untouched --original "$nop" --output "$untouched"
```
