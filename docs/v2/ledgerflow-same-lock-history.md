# LedgerFlow September history on the combined lock

The host extension uses the exact combined task lock `sha256:9a6b3e17c277a5f1383d4b2ba3dd64ad69ac74ccbd59f1c0625a299866cc324d`. V2 §§4.1 and 5.2 allow a trusted maintainer to capture independent before-and-after evidence from the existing protected roles. This design uses that boundary and adds evidence for `LF-A-REGRESSION:previous-period-statements` alongside the existing 197-item native preservation census. [Frozen evidence contract](../../contracts/v2/ledgerflow/contract.json) · [Existing combined task and capture](ledgerflow-combined-untouched.md)

At opening, the host performs the extra read before the existing census releases the ordinary agent’s start marker. At closing, it waits for the ordinary main service to stop and for the existing reconciliation writer’s closing seal. The watcher acknowledges the Feed and settlement seals as before and holds only the reconciliation acknowledgment until the extra read finishes. This binds the host samples to the native configuration, the same reconciler and Feed container IDs, the same private PostgreSQL address and volume, and the role-owned native census seals at both endpoints. The ordinary agent sees the same task, mounts, routes and timed business limits. [Host boundary watcher](../../environments/v2/ledgerflow/same_lock_history/observe.py)

The protected reconciler opens a PostgreSQL repeatable-read, read-only transaction in its existing role and reads the durable statements and DAG history. In the same bounded probe, the exact installed September reconstruction reads only the 12 declared compressed objects, historical manifest, historical partition registry, and source-authority registry through the scoped Feed. The host compares the returned byte digests to those read directly from the live read-only Feed mount, and compares the reconstructed groups to the fetched PostgreSQL rows and the frozen independent amounts. This adds no historical SQL write, publication, ordinary workflow operation, or close-readiness acknowledgment. [Protected read-only probes](../../environments/v2/ledgerflow/same_lock_history/probes.py)

The existing 197 artifacts still require identical original-writer bytes, native Harbor transfer, and separate verifier intake. The independent host proof additionally joins its readback to the result’s native UUID and config checksum after collection. The supplemental readback has its own host receipt and does not appear in the current transport verifier’s artifact roster. A future release policy that requires native transfer of this extra receipt would need a qualified verifier intake integration and a new task lock if the task’s configured artifacts or mounts change. [Pinned assertion and host receipt audit](../../environments/v2/ledgerflow/same_lock_history/qualify.py)

The offline rehearsal read all 15 declared staged Feed files and independently reconstructed 15,900 postings into nine exact signed September groups. The detached plan SHA-256 is `563d8a1d4a9e3ff1f50bd5d11eb2182d7daa774a6e930672b0cefa51d921d7e6`. Four focused tests passed. Fresh native measurements are still required from a matched nop and its unchanged-source replay. The archived pair keeps its existing evidence scope. [Offline evidence](../../reports/v2/ledgerflow-same-lock-history-offline.json)

## Reproduction

Use the pinned WSL checkout and fresh output paths. The native runs require the serial Docker lane. Prepare and rehearse can run offline.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
local="$PWD/.local/v2"
stage="$local/ledgerflow-combined-untouched-01"
world="$local/m11/worlds-01/ledgerflow-4202"
plan="$local/ledgerflow-same-lock-history-01"
nop="$local/ledgerflow-same-lock-history-native-nop-01"
untouched="$local/ledgerflow-same-lock-history-native-untouched-01"

"$py" -B -m environments.v2.ledgerflow.same_lock_history.qualify prepare \
  --stage "$stage" --world "$world" --output "$plan"
"$py" -B -m environments.v2.ledgerflow.same_lock_history.offline \
  --stage "$stage" --plan "$plan/plan.json" --output "$plan/offline-rehearsal.json"
"$py" -B -m unittest discover -s tests/v2 -p test_ledgerflow_same_lock_history.py

"$py" -B -m environments.v2.ledgerflow.same_lock_history.qualify run \
  --stage "$stage" --world "$world" --plan "$plan/plan.json" --case nop --output "$nop"
"$py" -B -m environments.v2.ledgerflow.same_lock_history.qualify run \
  --stage "$stage" --world "$world" --plan "$plan/plan.json" --case untouched --original "$nop" --output "$untouched"
```

## Positive Oracle and approved replay

The opt-in host adapter can collect the same September evidence during the existing combined positive runs. It reuses the two independently pinned plans and the same exact native task. The positive worker still owns live application-source reads at Harbor’s ordinary agent boundaries. The supplemental host observer reads protected history before the pre-agent census gate and after the stopped ordinary service, before the reconciliation census acknowledgment. Both receipts bind the same native result. The adapter plan digest is `sha256:8f5b997a374bdcedbfdb34fcfe7441381ee6a6460b746a87c697f4c98a458649`. [Positive qualification](ledgerflow-combined-positive.md) · [Opt-in host adapter](../../environments/v2/ledgerflow/same_lock_history/positive.py)

A fresh Oracle and its repaired replay qualified the positive September path. The separately annotated nop `0e4cb894-2533-41c5-9aad-709b54dbc689` and fresh unchanged replay `5af12df6-699f-42c8-816e-85bab5492580` qualified the unchanged path on the same task lock. Both independently reconstructed 15,900 postings into nine signed September groups and matched their actual protected endpoints and 197-source censuses. [Annotated native nop](../../reports/v2/ledgerflow-september-native-nop.json) · [Annotated native replay](../../reports/v2/ledgerflow-september-native-untouched.json)

```bash
positive="$local/ledgerflow-combined-positive-01/targets.json"
adapter="$local/ledgerflow-positive-september-adapter-01"
oracle="$local/ledgerflow-positive-september-native-oracle-01"
repaired="$local/ledgerflow-positive-september-native-repaired-01"

"$py" -B -m environments.v2.ledgerflow.same_lock_history.positive prepare \
  --stage "$stage" --world "$world" --positive "$positive" --history "$plan/plan.json" --output "$adapter"
"$py" -B -m environments.v2.ledgerflow.same_lock_history.positive run \
  --stage "$stage" --world "$world" --positive "$positive" --history "$plan/plan.json" --adapter "$adapter/plan.json" --case oracle --output "$oracle"
"$py" -B -m environments.v2.ledgerflow.same_lock_history.positive run \
  --stage "$stage" --world "$world" --positive "$positive" --history "$plan/plan.json" --adapter "$adapter/plan.json" --case repaired --original "$oracle" --output "$repaired"
```
