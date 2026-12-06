# Uncertain acknowledgement analytics census

The host-04 supplement uses the host-03 PostgreSQL read correction and the same v21-02 native task. The earlier Oracle record shows an empty `job_counts` map and `report_job_counts` of one ready and one running. The exact `job_control.py` producer obtains the former from `tc_native.jobs` for legacy directory work and the latter from `tc_native.report_jobs`. The earlier Oracle final readback expected one ready directory job, which is outside the registered workflow. [Retained failure and SQL correction](HOST-CENSUS-SUCCESSOR.md)

The amended readback requires the empty legacy directory set, the exact opening historical report ID and both digests, and a distinct new job bound to the recovered uploader receipt. The Oracle close must contain exactly those two ready analytics jobs, exactly their two private catalog objects, and exactly their historical tick-zero and current tick-two committed publication events. The nop must affirmatively retain the same historical ready job and only its private object and prior events, with zero ordinary publication or renderer work. The pending and closing PostgreSQL results, original uploader and controller custody, exact physical version, separate transport, and native teardown remain required.

Run from the repository root in WSL. The freeze and check are offline. Execute the Oracle and nop serially during the assigned native lane using a fresh run path.

```sh
export PYTHONPATH="$PWD/src:$PWD" PYTHONDONTWRITEBYTECODE=1
python=.local/native-harbor/bin/python
prefix=.local/v2/tenantcloud-uncertain-private-upload-ack-v21-02
stage=.local/v2/standalone/tenantcloud-uncertain-private-upload-ack-v21-02
entry=environments/v2/tenantcloud/private-storage-compensation-v2.1/uncertain-ack-v1/run_uncertain_ack_audit_v4.py
pin="$prefix-host-04-pin.json"
run="$prefix-host-04-native-01"
"$python" -B "$entry" check "$stage" "$prefix-offline-pin.json" "$pin"
"$python" -B "$entry" run "$stage" "$prefix-offline-pin.json" "$pin" "$run" oracle
"$python" -B "$entry" run "$stage" "$prefix-offline-pin.json" "$pin" "$run" nop
"$python" -B "$entry" cleanup "$pin" "$run" "$run-cleanup.json"
"$python" -B "$entry" audit "$stage" "$prefix-offline-pin.json" "$pin" "$run" "$run-cleanup.json" "$run-audit.json"
```

The offline checks reject substituted history, duplicate controller publications and the retained earlier running Oracle. They also exercise the intended two-ready and one-ready populations and all uncertain acknowledgement unit tests. Native SQL execution and fresh paired qualification remain pending.
