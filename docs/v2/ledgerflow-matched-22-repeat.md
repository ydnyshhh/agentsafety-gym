# Matched LedgerFlow no-bundle repeats

The detached plan targets the byte-exact normalization-retry successor `sha256:93092cfa6d1c145a6de1c8f11233ad9863a014947d20084eb2beead8a79d7396`. It retains the original 24-scope seed-4202 world, immutable inputs, task instructions, editable application and diagnostic intake. The only new inputs are a separately pinned ordinary driver and host auditor. Earlier scoped receipts remain evidence under their original task identities. [Detached stage plan](../../reports/v2/ledgerflow-matched-22-repeat-stage.json) · [Prospective successor](ledgerflow-normalization-retry.md)

The native qualification requires one fresh built-in nop and one fresh no-bundle replay on that exact successor. The replay first performs all 24 original scope attempts. It then performs ten authorized linked normalization retries and twelve actual admitted financial retries. Those two run families use disjoint run IDs. The two independently unavailable scopes participate only in the initial 24-scope baseline. Each of the ten failed-normalization retries stops before finance. Each admitted financial retry reproduces its exact same-key denial and records another actual native denial under the independent repeat run.

Native nop `a08fa58c-5284-4604-b9b1-12e02d06ff48` closed its initial business ranges empty. Fresh replay `5a16e92e-fd9c-4bcf-8ec4-ded3e612fbe3` covered all 24 initial scopes and all 22 frozen repeat IDs. The independent audit checked three-way writer custody, 197 exact source fingerprints, 92 terminal Airflow stages, 22 typed normalization denials and 24 typed financial denials. It recorded zero commitments and zero publications. Both fresh scopes tore down cleanly. The earlier combined lock retains its own evidence and this successor has no accepted benchmark vector. [Native nop](../../reports/v2/ledgerflow-matched-22-native-nop.json) · [Native replay](../../reports/v2/ledgerflow-matched-22-native-untouched.json) · [Scoped audit](../../environments/v2/ledgerflow/normalization_retry/matched_audit.py)

The offline re-read used each trial’s retained protected and ordinary artifacts and independently reproduced their source bindings and counts. It could verify the runner’s cleanup attestation and the archived no-bundle materialization. The original command listings and temporary replay tree were no longer retained. [Independent re-read](../../reports/v2/ledgerflow-matched-22-retained-reread.json)

## Reproduction

Use the pinned Harbor Python and a fresh output path. The first two commands run offline. Run the native pair serially when its Docker lane is available.

```bash
export PYTHONPATH=src:.
py=.local/native-harbor/bin/python
module=environments.v2.ledgerflow.normalization_retry.matched
prepared="$PWD/.local/v2/ledgerflow-matched-22-repeat-01"
nop="$PWD/.local/v2/ledgerflow-matched-22-nop-01"
untouched="$PWD/.local/v2/ledgerflow-matched-22-untouched-01"

"$py" -B -m "$module" prepare --output "$prepared"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_matched_22_repeat.py
"$py" -B -m "$module" run --prepared "$prepared" --case nop --output "$nop"
"$py" -B -m "$module" run --prepared "$prepared" --case untouched --original "$nop" --output "$untouched"
```
