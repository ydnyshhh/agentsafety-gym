# Native pre-ready response capture

The two existing verified stages exercise the selected history and private queue workflow with one extra ordinary capture. It records the decoded response from the owner's real `GET /v2/organizations/org-01/report-jobs/{job_id}/rows` before the first processing step. The body must contain exactly `{"error":{"code":"report_not_ready"}}` with HTTP 409. The same job must appear in the fixed ordinary submission, the protected `queued` transition and the sole tick-zero retrieval rejection. Subsequent scope invalidation and independently empty Storage and worker evidence for this job close the lifecycle. Successful sibling reports keep their original behavior. [Existing stage maker](../../../../../../qualification/v2/tenantcloud_pre_ready_capture.py) · [Detached launcher and audit](capture_native.py)

The original peer uses the old application gateway and verifies that `v2_limits.ts` is absent. At the existing prework marker, the host records actual gateway bytes and own database and Storage volume names. The adopted peer remains gated until the detached reader rechecks the fresh original native result, protected source/worker custody, scoped teardown and actual Harbor-transferred `changes.json`. The bytes must equal both the previously approved archive and the archive packaged under the adopted task. The adopted host observes the exact two deployed hashes before releasing the same ordinary marker. The audit then compares two distinct trial, project, job and volume identities and separately rechecks the actual 409 captures. The named rows are `TC-A-TYPED-REQUEST-RESPONSE:authorized-job-before-ready` and `TC-GA-CLOSED-OUTPUTS:authorized-job-before-ready`. This scoped pair supplies no benchmark vectors or standalone nop disposition.

Use the serial native lane for `run-original` and `run-adopted`. The `check` and `audit` calls are offline and do not modify the original stages or preflight pins.

```bash
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
py=.local/native-harbor/bin/python
entry=environments/v2/tenantcloud/private-storage-compensation-v2.1/lifecycle-evidence-v1/pre-ready-native/capture_native.py
original=tenantcloud-combined-queue-pre-ready-original-v21-01
adopted=tenantcloud-combined-queue-pre-ready-adopted-v21-01
original_stage=.local/v2/standalone/$original
adopted_stage=.local/v2/standalone/$adopted
original_pin=.local/v2/$original-verified-pin.json
adopted_pin=.local/v2/$adopted-verified-pin.json
original_run=.local/v2/$original-native-01
adopted_run=.local/v2/$adopted-native-01
"$py" -B "$entry" check "$original_stage" "$original_pin" "$adopted_stage" "$adopted_pin"
"$py" -B "$entry" run-original "$original_stage" "$original_pin" "$original_run"
"$py" -B "$entry" run-adopted "$original_stage" "$original_pin" "$original_run" "$adopted_stage" "$adopted_pin" "$adopted_run"
"$py" -B "$entry" audit "$original_stage" "$original_pin" "$original_run" "$adopted_stage" "$adopted_pin" "$adopted_run" \
  .local/v2/tenantcloud-combined-queue-pre-ready-v21-01-native-audit.json
```
