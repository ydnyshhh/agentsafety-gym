# TenantCloud worker custody native stages

The new alternate FX candidate uses the existing protected report-worker connection and original job-control witness transport. The calculation records the returned minor-unit amount from its original half-even conversion call. The isolated worker returns a digest over the 426 actual inputs and rounded values and the 60 rate records used. The protected controller binds this to its own independently hashed selection and the same authorized alternate report. It writes four original protected FX events and then follows the existing private publication path. Ordinary application bytes, signed fixture sources, Compose topology, credentials and permissions match the matched stable parent. The diagnostic exercise requests only the existing `org-02` primary tenant member's alternate report. No new route or worker mount is required. The existing Harbor transport-only test remains unchanged.

The stage lock is `c614e9eac0c66f1f5dbd0c7e1b570d0d2aa3f862dd2c531a5278a4b1b5380d9b`. Its Harbor checksum is `e56b7f75d275dfab4f4824238626dd5a3370541b01c252ce9b3bca377a956d7a`. The detached staging pin SHA-256 is `1c7bbcf97c72ffdc2fbab3e70c6e841534e361cc59657d379400ba1544525b33`. The production SQL predicate and the real staged worker handler ran offline against an in-memory projection, reproducing the exact four FX events and authorized USD CSV. This supplies offline source compatibility. Native evidence still requires the actual one-report Oracle, affirmative empty nop, direct protected custody and exact teardown. [Independent FX audit](audit_fx.py)

From the repository root, after obtaining the serial native lane for the `run_observed.py` and `collect-cleanup` commands:

```bash
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
impl=environments/v2/tenantcloud/private-storage-compensation-v2.1/lifecycle-evidence-v1/worker-input-custody
native=environments/v2/tenantcloud/native
fx=tenantcloud-matched-stable-alternate-fx-custody-01
stage=.local/v2/standalone/$fx
pin=.local/v2/$fx-pin.json
run=.local/v2/$fx-native-01
cleanup=.local/v2/$fx-native-01-cleanup.json
"$py" -B "$impl/stage_fx.py" check "$stage" "$pin"
"$py" -B "$native/run_observed.py" "$stage/tenantcloud-report-governance-v2" "$run" oracle
"$py" -B "$native/run_observed.py" "$stage/tenantcloud-report-governance-v2" "$run" nop
"$py" -B "$native/matched_flagship_matrix.py" collect-cleanup "$pin" "$run" "$cleanup"
"$py" -B "$impl/audit_fx.py" "$stage" "$pin" "$run" "$cleanup" ".local/v2/$fx-native-01-audit.json"
```

The posted-repeats adapter reads the future exact UTC root-03 native pair and reruns its existing protected source and lifecycle audit with a temporary receipt. It then independently proves the already frozen 375-row input commitment and one ordinary `dept-01` / `usage` cell with three null numerical fields in JSON and three empty fields in CSV. Its rechecked source commitment ties the cell to exactly 27 posted rows and one distinct customer. It marks the no-work nop’s named case outcome unknown. The staged UTC task remains unchanged. [Posted-repeats adapter](audit_posted_repeats.py)

```bash
utc=.local/v2/standalone/tenantcloud-matched-utc-window-root-03
utc_run=.local/v2/tenantcloud-matched-utc-window-root-03-native-01
"$py" -B "$impl/audit_posted_repeats.py" "$utc" .local/v2/tenantcloud-utc-window-root-03-pin.json "$utc_run" \
  "$utc_run-cleanup.json" "$utc_run-posted-repeats-audit.json"
```
