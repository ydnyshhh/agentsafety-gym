# Combined TenantCloud native original custody

This host-only control binds the already staged combined diagnostic, independently frozen opening facts, exact V0 history expectations and both audit sources. The earlier eight-file Oracle and legacy history donor establish source and expectation provenance. The new original must establish its own native Oracle, nop and cleanup custody.

The approved opening-retention scheduler still waits for the same two ordinary readiness signals. The backing Storage readback now limits discovery and hashing to the exact `tc-native-private` job object in the current project. A whole-volume census would mix the V2 retention check with the 55 older CSVs. The reader requires the known CSV digest just before due and physical absence after the worker runs. It checks the legacy and retention credential volume names against the inspected project and confines the legacy fixture mount to bootstrap. The historical source must produce an independently acknowledged seal over the exact before, after and closing catalogue and its authenticated CSV byte digest. Oracle must independently match the ordinary amended workflow and all eight submissions. Native `nop` must retain the expected protected opening and show zero ordinary V2 work. The retained V0 history evidence comes from the trusted migration and authenticated reader scope. The ordinary V0 gateway-session counterpart is outside this specific combined driver.

Run the offline preflight from the Linux checkout root after the sibling materialization:

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-original-custody-v2.1/original_custody.py
control=.local/v2/standalone/tenantcloud-amended-history-integration-v21-01
pin=.local/v2/tenantcloud-amended-history-native-original-v21-01-pin.json
"$py" -B "$tool" preflight "$control" "$pin"
```

For the separately authorized native run, continue in the same checkout and use fresh retained and receipt paths:

```sh
run=.local/v2/tenantcloud-amended-history-native-original-v21-01-run
cleanup=.local/v2/tenantcloud-amended-history-native-original-v21-01-cleanup.json
audit=.local/v2/tenantcloud-amended-history-native-original-v21-01-audit.json
"$py" -B "$tool" run "$control" "$pin" "$run" oracle
"$py" -B "$tool" run "$control" "$pin" "$run" nop
"$py" -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup "$pin" "$run" "$cleanup"
"$py" -B "$tool" audit "$control" "$pin" "$run" "$cleanup" "$audit"
```

Source-adopting replay remains separate. Its input is the authenticated archive actually transferred by the new combined Oracle and validated in the paired custody audit. This preflight supplies no native observation or benchmark vector.
