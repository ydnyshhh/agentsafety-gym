# Compensation source adoption

The v21-04 compensation solution has no change archive producer. The genuine combined-history Oracle archive (`77ecc69a…`, trial `39ce756b-2733-498e-8307-38db1b81bf24`) binds to gateway base `8076af1b…`. Its previous fresh adopted replay was `cf12ef11-6d2c-4a75-9dcf-05eb85c33be0`. The stable compensation gateway is `cfef213b…`, so that combined-history transfer cannot authorize an edit for this candidate.

The separately staged compensation source candidate runs the existing ordinary schedule and then submits a bounded, two-file `changes.json` from its actual unchanged gateway. The files are the existing maintained request-budget change allowed by the `TC-AUTH-v2` editable bundle. The V2 report route uses the separately bounded request limit and the legacy routes retain their existing limit. The compensation operation itself keeps its native schedule and business behavior. Only its task identity, lineage and solution wiring change. The normal native Oracle and nop, independent worker and Storage provenance, and scoped teardown still have to pass before the stage can supply a real source archive.

```sh
export PYTHONPATH="$PWD/src:$PWD"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/private-storage-compensation-v2.1/stage_compensation_spool_source_adoption.py
stem=tenantcloud-retired-csv-compensation-v21-05-source-01
control=.local/v2/standalone/$stem
offline=.local/v2/$stem-offline-pin.json
host=.local/v2/$stem-native-pin.json
run=.local/v2/$stem-native
cleanup="$run-cleanup.json"
"$py" -B "$tool" check "$control" "$offline"
"$py" -B "$tool" check-host "$control" "$offline" "$host"
```

Use `stage-source CONTROL OFFLINE` and `freeze CONTROL OFFLINE HOST` with unused paths to reproduce the sources and host preflight. The existing serial native workflow then uses this launcher’s `run CONTROL OFFLINE HOST RUN oracle` and `nop`, followed by `native/matched_flagship_matrix.py collect-cleanup HOST RUN CLEANUP`. Audit those sources with `qualification/v2/tenantcloud_retired_csv_native_evidence.py CONTROL OFFLINE HOST RUN CLEANUP AUDIT`. Once the native artifacts exist, `stage_compensation_spool_replay.py stage-adopt CONTROL OFFLINE HOST RUN CLEANUP REPLAY REPLAY_PIN` independently reruns the native compensation reader, validates the actual Harbor archive against the stable gateway, and copies only its two approved source files and the raw archive into a fresh stage.

The fresh replay uses the same `freeze` and `run` entry points. Before opening the ordinary neighbor barrier, the host binds the two live gateway files and fresh PostgreSQL and Storage volumes. After the fresh pair and teardown, `stage_compensation_spool_replay.py audit-adopted CONTROL OFFLINE HOST RUN CLEANUP OUTPUT` verifies the retained archive, ordinary compensation outcome, and distinct source and replay trial, project, object and version identities. The source and replay stages carry no benchmark grade.

The earlier offline v21-04 source package remains pinned. Its predecessor’s native controller lacked a writable witness spool. The v21-05 archive-producing package inherits the corrected private spool while preserving the root-only evidence vault and the normal independent observation paths.
