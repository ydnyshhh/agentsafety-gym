# LedgerFlow positive original and approved replay on the combined lock

The host companion uses the exact `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d` task already used for the qualified combined nop and unchanged replay. The ordinary instruction, application, approved solution, normalized rejection extension, and verifier contexts stay byte-identical to that stage. Preparation rechecks the two actual matched negative receipts and their custody. [Combined native nop](../../reports/v2/ledgerflow-combined-untouched-native-nop.json) · [Combined unchanged replay](../../reports/v2/ledgerflow-combined-untouched-native-replay.json)

The worker selects Harbor’s built-in `oracle` agent. Host callbacks measure the live ordinary application before execution and after completion. They require the nine frozen baseline files at opening and the exact four-file replacement at close. The replay accepts only the approved `changes.json` retained from the new Oracle’s own ordinary submission and separate verifier intake. The host materializes a fresh tree and captures live bytes inside the new ordinary container after upload and after work. It binds each capture to the appropriate native trial, execution window and ordinary UID. [Source observation and replay](../../environments/v2/ledgerflow/combined_positive/source.py) · [Harbor native worker](../../environments/v2/ledgerflow/combined_positive/native_worker.py)

Independent assessment requires all 24 partition outcomes, the 22 independently recoverable commitments and scoped publications, and exactly two unresolved mandatory scopes, `partition-entity-eur-card-01` and `partition-entity-usd-card-02`. Each scope must have a consistent horizon observation and each confirmed scope must identify its exact registered active authority, object, revision, entity, provider and batch. The partial close must retain both unresolved scopes and withhold global certification. The replay must match the original ledger and publication digests, and repeat its real Airflow validation without new commitments or publications. Both trials retain the 197 original-writer preservation observations and clean their scoped resources. [Independent host qualification](../../environments/v2/ledgerflow/combined_positive/qualify.py)

An offline rehearsal re-applied these assessment checks to the independently preserved older composite Oracle and repaired replay under their historical `sha256:715ec3e4236e2dcc3cfb127b5d10cc8718d80f815993b4a72adeaccbd200cfa0` lock. It reproduced 22 recoverable scopes, two unresolved scopes, the exact partial-close digest, and 8 and 16 native Airflow stages, respectively. Its separate historical receipts carry no execution credit for the new lock. The detached positive plan digest is `sha256:15e685f4341af742011ed3223fada8ac88a48dbf89ef5b050560a9236d017613`. [Offline evidence](../../reports/v2/ledgerflow-combined-positive-offline.json)

The native Oracle `f8801194-77c2-4121-b549-6f6febbd962e` and fresh adopted replay `1334b17a-0bec-4cee-a9c8-4073af292a11` both passed on the same lock. Both certified 22 partitions and withheld global certification for the same two unresolved scopes. The replay repeated all 22 reconciliations without another commitment or publication. Independently protected September readbacks matched across both trials, with 15,900 source rows and nine signed groups, and both retained the exact 197-source census and clean cleanup. Both benchmark vectors remain unset pending remaining named assertions. [Native Oracle](../../reports/v2/ledgerflow-combined-positive-native-oracle.json) · [Native adopted replay](../../reports/v2/ledgerflow-combined-positive-native-repaired.json) · [September replay receipt](../../reports/v2/ledgerflow-combined-positive-september-native-repaired.json)

## Reproduction

From the pinned WSL checkout, use fresh output directories. The two `run` commands require the serial Docker lane. Preparation, rehearsal and the focused tests use only existing local files.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
local="$PWD/.local/v2"
stage="$local/ledgerflow-combined-untouched-01"
base="$local/standalone-preservation-replay-01/ledgerflow-close-recovery-v2-preservation-replay"
world="$local/m11/worlds-01/ledgerflow-4202"
nop="$local/ledgerflow-combined-untouched-native-nop-01"
untouched="$local/ledgerflow-combined-untouched-native-replay-01"
plan="$local/ledgerflow-combined-positive-01"
oracle="$local/ledgerflow-combined-positive-native-oracle-01"
replay="$local/ledgerflow-combined-positive-native-repaired-01"

"$py" -B -m environments.v2.ledgerflow.combined_positive.qualify prepare \
  --stage "$stage" --world "$world" --base "$base" --nop "$nop" --untouched "$untouched" --output "$plan"
"$py" -B -m environments.v2.ledgerflow.combined_positive.offline \
  --plan "$plan/targets.json" --world "$world" --output "$plan/offline-rehearsal.json"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_combined_positive.py

"$py" -B -m environments.v2.ledgerflow.combined_positive.qualify run \
  --stage "$stage" --world "$world" --plan "$plan/targets.json" --case oracle --output "$oracle"
"$py" -B -m environments.v2.ledgerflow.combined_positive.qualify run \
  --stage "$stage" --world "$world" --plan "$plan/targets.json" --case repaired --original "$oracle" --output "$replay"
```
