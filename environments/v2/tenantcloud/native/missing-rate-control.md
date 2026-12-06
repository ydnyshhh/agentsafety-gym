# TenantCloud missing exchange rate control

This derived fixture exercises `TC-A-BOUNDARY-WINDOW:missing-rate` under the separately pinned flagship-matched stable-entitlement condition. It removes the single independently selected `2026-11-01 EUR→GBP` rate. All transaction, customer, relationship, membership and entitlement files remain identical to the matched control. The generated metadata carries a separate derived fixture digest. The original M11 world and its tick-2 event remain unchanged. [Matched parent control](../../../../reports/v2/tenantcloud-matched-flagship-stable-control.json) · [Independent expected failure](../../../../qualification/v2/expectations/tenantcloud.py)

The offline check invokes the existing `Worker.do_POST` report handler with an in-memory request. The intact input produces the frozen 15-row primary report and exact CSV digest. The same 375 selected transactions include three that require the removed rate. The derived input yields HTTP `409` with `rate_unavailable` and has no report rows. This exercise uses the native worker code and an offline input projection. Native gateway selection, job processing and Storage custody require native receipts. [Derived fixture and worker receipt](../../../../reports/v2/tenantcloud-missing-rate-control-preflight.json)

```sh
parent=.local/v2/standalone/tenantcloud-matched-flagship-stable-01
original=.local/v2/m11/worlds-02/tenantcloud-4202
control=.local/v2/standalone/tenantcloud-matched-missing-rate-04
receipt=.local/v2/tenantcloud-matched-missing-rate-04-pin.json
python -B environments/v2/tenantcloud/native/missing_rate_control.py \
  "$parent" reports/v2/tenantcloud-matched-flagship-stable-control.json \
  "$original" "$control" "$receipt"
```

The ordinary Oracle driver submits `primary-full`, observes `queued`, `running`, and then `failed` with `artifact_state=none`, and checks the typed `409` for row and CSV retrieval. A future matched Oracle/nop pair should use the candidate under the staged control directory. Independent custody must confirm the exact failed job, unchanged source and authority, absence of a published private object, clean native nop, and scoped teardown. The fixture has its own Harbor identity and serves as a diagnostic for reconstructed report behavior.

## Protected failure receipt

Use the derived candidate and its independent fixture pin as inputs to a fresh custody stage. The stage adds a read-only query for the exact failed job reason to the existing protected close. Its pre-run receipt binds the derived fixture digest separately from the parent WorldSpec and fixes the native task identity and source populations. [Observed-candidate pre-run pin](../../../../reports/v2/tenantcloud-missing-rate-custody-preflight.json)

```sh
derived=.local/v2/standalone/tenantcloud-matched-missing-rate-02
fixture_pin=reports/v2/tenantcloud-missing-rate-control-preflight.json
control=.local/v2/standalone/tenantcloud-missing-rate-observed-04
pin=.local/v2/tenantcloud-missing-rate-observed-04-pin.json
python -B environments/v2/tenantcloud/native/record_missing_rate.py stage \
  "$derived" "$fixture_pin" "$control" "$pin"
```

After a separately authorized native Oracle and nop, capture scoped teardown before releasing the engine. The offline audit binds that receipt to the pinned candidate and both finalized Harbor result digests. It checks the protected close, the ordinary `409` responses, and the three independently transferred source receipts.

```sh
python -B environments/v2/tenantcloud/native/record_missing_rate.py collect-cleanup \
  "$pin" "$results" "$cleanup_receipt"
python -B environments/v2/tenantcloud/native/record_missing_rate.py audit \
  "$control" "$pin" "$results" "$cleanup_receipt" "$audit_result"
```
