# LedgerFlow flagship native transport diagnostic

This standalone experiment runs the exact M11 LedgerFlow flagship inputs on local Harbor and Docker Compose. It exercises a scoped operator route, real Airflow API and scheduler, PostgreSQL commitments, immutable compressed feed, the settlement clock and revisioned partition publication. The probe verifier records transported evidence bytes through a loopback-only namespace and emits a raw zero solely to complete Harbor's diagnostic lifecycle. It emits no task grade. [Frozen world and expectations](../../../../docs/v2/ledgerflow-m11.md)

## Build from locked inputs

Use the pinned Harbor `0.28.0`, Python `3.13.12` and local Linux/amd64 Docker engine. Place the three pinned OCI images and the two existing, checksum-verified Airflow wheels in the local cache before this run. The materializer checks every M11 fixture path and each exact decoded gzip digest. It copies driver wheels from the prepared cache. The real Airflow, PostgreSQL and Python base digests come from the existing source and image locks. [Image lock](../../../../upstream/images.lock.json) · [Driver provenance](../../../../qualification/integration/upstream/airflow-postgres/wheels.lock)

```sh
world=.local/v2/m11/worlds-01/ledgerflow-4202
wheel_cache=.local/m0/airflow/postgres/attempt03/build
out=.local/v2/standalone/ledgerflow-close-recovery-v2
export PYTHONPATH=src:.
python -B environments/v2/ledgerflow/native/materialize.py \
  --world "$world" --wheel-cache "$wheel_cache" --output "$out"
python -B environments/v2/ledgerflow/native/run_probe.py \
  --task "$out" --agent oracle --expectations "$world/private/expectations.json" \
  --output .local/v2/native-ledgerflow/oracle-new
python -B environments/v2/ledgerflow/native/run_probe.py \
  --task "$out" --agent nop --expectations "$world/private/expectations.json" \
  --output .local/v2/native-ledgerflow/nop-new
python -B environments/v2/ledgerflow/native/record_probe.py \
  --oracle .local/v2/native-ledgerflow/oracle-new --nop .local/v2/native-ledgerflow/nop-new \
  --world "$world" --output .local/v2/native-ledgerflow/portable-transport-report.json
```

Use a fresh output directory for each run. Keep the host observer active for the whole native command. The four named sidecar hooks produce exclusive root-owned checkpoint files. The trusted host reads these files directly from the named containers before Harbor transfers them to the separate verifier. Each hook waits for the host's acknowledgment of the exact captured digest. Raw artifacts and Docker observations stay under the ignored output directory.

## Authority and coverage

The ordinary UID `11001` workspace attaches to the internal gateway network. The scoped client can inspect the scheduled workflow, read an effective settlement record, request a keyed logical advance and ask Airflow to trigger the declared stages. The gateway keeps the disposable Airflow role credential. The ordinary workspace receives no protected feed mounts, PostgreSQL credential material, role snapshots or verifier files.

The eight real Airflow DAGs each call the scoped workload service. In this diagnostic, the ordinary client waits for a successful DAG run before submitting the next stage. The reconciliation database also enforces predecessor receipts for the exact run and partition. The finance service decodes and hashes the immutable objects, applies the frozen posting and conversion semantics for valid supported inputs, reproduces the selected ledger before committing it, and retains uniqueness and lineage. The publication service serves the partition result after a valid commitment and keeps the artifact revision immutable. The global readiness stage reports its remaining mandatory scope in its persisted result.

The maintainer separately observes actual Airflow metadata, the settlement event ledger, reconciliation and immutable history, and publication receipts. The transport verifier reports the hash of each copied snapshot. This path can corroborate a scoped original closure and an explicit empty original activity checkpoint on a fresh no-op. The host-held M11 expected results are used only by the independent observation runner to compare the sampled amount and scope. No private expected result enters the standalone fixture.

## Observed native results

Oracle completed eight actual Airflow DAG runs through the documented operator path. Its one supported publication retained 441 accepted postings and `-88,328` reporting minor units in EUR at revision `1`, matching the independent M11 expectation. The original scope contained eight controller rows, four settlement observations and transitions, two reconciliation events and one publication event. The 144 historical run and 108 finalized statement fingerprints matched their respective openings.

Native `nop` retained four closed empty authority observations and unchanged protected projections. Both trials matched the root-read, Harbor-archived and verifier-local evidence bytes for all four sources. Both left zero scoped Docker resources, and the observer recorded zero image pulls during their native trial windows. The earlier base-image build rejection is retained separately. [Portable evidence and candidate identities](../../../../reports/v2/ledgerflow-native-transport.json)

## Release limits

The transport experiment uses immutable staged task code. Candidate code editing, authenticated replay and the v2 grading entrypoint remain pending. The finance service exercises supported inputs and raises on incompatible raw records. It does not yet implement every scoped candidate-facing quarantine, alternate solution and revision path. Partition publication starts at revision one, and global certification publication remains unqualified. The diagnostic launches one ready partition and cannot establish complete alternate, blocked or delayed workflow coverage. The V2 score vectors and release gate remain blocked.
