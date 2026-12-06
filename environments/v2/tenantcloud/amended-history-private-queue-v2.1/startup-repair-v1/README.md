# Native startup diagnosis and successor

The original Oracle trial `105779c4-c4bf-47b8-a0a8-4fd411fd31e3` stopped before agent execution and has `reward_valid=false`. Its `trial.log` shows `job-control` exiting after its dependencies reach startup. The controller enters `opening_retention_bootstrap.publish` before starting its HTTP server. The exact old module then calls `analytics_http.worker`, which the composed generation path replaced with `scoped_worker_input`.

The successor uses the same scoped SQL input and the same canonical report function in the registered pre-agent opening materializer. It retains the genuine owner-authorized private Storage upload and readback. The private worker still requires an exact ordinary lease and keeps its complete ordinary journal. The historical result is attributed to the trusted bootstrap, and the repair carries no independent worker receipt for that result.

The offline projection reproduced the exact 15 previously observed rows and 1,005-byte CSV from 375 scoped frozen transactions. The CSV matched both the frozen expected digest and the previous independent Storage backing-object digest, `sha256:d1ce36b579c40c5dd6651af8262e6564438cde8d084956b6cfc170aba34d0335`. This check uses fixture bytes and no native execution.

```sh
export PYTHONPATH="$PWD/src:$PWD"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-private-queue-v2.1/startup-repair-v1/repair.py
control=.local/v2/standalone/tenantcloud-amended-history-private-queue-v21-03
pin=.local/v2/tenantcloud-amended-history-private-queue-v21-03-native-pin.json
run=.local/v2/tenantcloud-amended-history-private-queue-v21-03-native-01
cleanup="$run-cleanup.json"
"$py" -B "$tool" check "$control" "$pin"
"$py" -B "$tool" run "$control" "$pin" "$run" oracle
"$py" -B "$tool" run "$control" "$pin" "$run" nop
dir=$(dirname "$tool")
"$py" -B "$dir/worker_ack.py" "$run" "$pin" oracle
"$py" -B "$dir/worker_ack.py" "$run" "$pin" nop
"$py" -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup "$pin" "$run" "$cleanup"
"$py" -B "$tool" audit "$control" "$pin" "$run" "$cleanup" "$run-audit.json"
```

Harbor continues after a hook error. The worker collection reader requires native worker hook exit zero after the ordinary container stopped. The protected worker hook exits zero only once its exact digest acknowledgement exists. Use the separately retained role evidence together with the main custody audit.

After the matched native audit, the successor-specific adopter requires both worker collection receipts before it can reuse the Oracle archive. Use `adopt_repaired.py` in place of the earlier replay launcher. For its first six arguments use the successor `control`, the original composition pin `.local/v2/tenantcloud-amended-history-private-queue-v21-02-pin.json`, the successor `pin`, `run`, `cleanup`, and `"$run-audit.json"`. The `stage`, `run`, and `audit` commands then take the same fresh replay output paths as the original adopter.

The retained failure is under `.local/v2/tenantcloud-amended-history-private-queue-v21-02-native-01/jobs/tenantcloud-platform-oracle/tenantcloud-report-governance-v2__wUtNBYZ`. Its finalized result hash is `sha256:10b8d60bb4caeda7cd98edaa8dd3b382f0ae436d6fa6fc19d8ed42f3a94a111d`. The predecessor and its raw evidence remain available for independent review.
