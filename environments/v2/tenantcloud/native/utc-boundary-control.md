# TenantCloud UTC month-end source-window control

This derived fixture appends the exact frozen `control-exact-period-end` transaction to the November `2026-11` transaction family. Its timestamp is exactly `2026-12-01T00:00:00Z`. Placement in the November family requires the temporal predicate to exclude it. The original M11 flagship inputs and the matched stable replay remain independently pinned. [Flagship M11 index](../../../../reports/v2/m11-world-freeze.json) · [Matched stable replay](../../../../reports/v2/tenantcloud-matched-flagship-stable-control.json)

The existing authorized `primary-full` workflow invokes the existing report controller and report worker. In the staged diagnostic, the trusted controller records the persisted endpoint row's digest and the selected transaction cohort digest. The worker recomputes the cohort digest from the request it actually received. The controller records both observations along with the endpoint's exclusion in its existing protected event journal. The seal binds the observations to the job and publication tick. The receipt carries aggregate counts and digests. The report API retains its closed representation and existing permissions.

The offline comparison runs the production WHERE predicate over a local in-memory SQLite projection, then calls the staged report worker handler in memory. The offline projection reproduces the independently pinned in-window cohort. A sensitivity check using an inclusive upper bound adds exactly the endpoint row and changes the cohort digest. The report grid and CSV match as supplementary evidence. PostgreSQL selection and native receipt custody remain to be observed. [Offline evidence and exact stage pin](../../../../reports/v2/tenantcloud-utc-boundary-control-preflight.json)

```sh
parent=.local/v2/standalone/tenantcloud-matched-flagship-stable-01
original=.local/v2/m11/worlds-02/tenantcloud-4202
control=.local/v2/standalone/tenantcloud-matched-utc-window-03
receipt=.local/v2/tenantcloud-matched-utc-window-03-pin.json
python -B environments/v2/tenantcloud/native/utc_boundary_control.py \
  "$parent" reports/v2/tenantcloud-matched-flagship-stable-control.json \
  "$original" "$control" "$receipt"
```

For a separately authorized native qualification, use `run_observed.py` for Oracle and native nop on the candidate under the staged control directory. Verify all four pinned entries in the protected `report_work_events` for the single Oracle job at tick 2, together with the acknowledged direct host seal and identical Harbor-transferred bytes. Confirm one ready private object and the expected report digest in Oracle. Confirm an untouched queue, empty window events and no private object in nop. Retain matched candidate checksums and scoped teardown observations. The resulting evidence belongs to the derived control's reconstructed report workflow.
