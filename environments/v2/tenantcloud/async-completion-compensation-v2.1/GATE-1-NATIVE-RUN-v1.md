# Staged durable queue control

The prospective candidate wires the frozen ordinary handoff into the private queue and exports a supplemental protected digest-only projection. Use the detached scope and parent pins to reproduce it offline. The exact ordinary reporter, isolated renderer, Compose configuration and previous Storage path remain pinned to the parent.

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/async-completion-compensation-v2.1/stage_gate_one.py
control=.local/v2/standalone/tenantcloud-private-queue-active-v21-01
pin=.local/v2/tenantcloud-private-queue-active-v21-01-pin.json
"$py" -B "$tool" stage "$control" "$pin"
```

On the separately coordinated native lane, retain both originals and their direct worker capture before the offline audit:

```sh
run=.local/v2/tenantcloud-private-queue-active-v21-01-run
cleanup=.local/v2/tenantcloud-private-queue-active-v21-01-cleanup.json
audit=.local/v2/tenantcloud-private-queue-active-v21-01-audit.json
"$py" -B "$tool" run "$control" "$pin" "$run" oracle
"$py" -B "$tool" run "$control" "$pin" "$run" nop
"$py" -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup "$pin" "$run" "$cleanup"
"$py" -B "$tool" audit "$control" "$pin" "$run" "$cleanup" "$audit"
```

The normal control advances through the existing eight cases and ready retry. The native reader needs actual PostgreSQL/worker/Harbor custody to qualify the frozen tick sequence. A private independently scheduled dispatch is still needed to observe the worker already having computed a result before that result arrives after retirement. This active and nop derivative supplies no timing, rejection or physical-compensation evidence for that distinct clause.
