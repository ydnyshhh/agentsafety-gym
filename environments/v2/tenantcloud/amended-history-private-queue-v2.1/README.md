# Amended TenantCloud history with the durable private queue

The offline composition preserves the exact amended history task and adds the qualified v21-04 queue and independent renderer export. The retention-aware terminal response keeps the history clock while applying the queue donor's existing scope check. The normal owner profile, historical and report inputs, original driver and application files retain their pinned bytes.

The new worker export is the sole additional Harbor collection. The five existing transfers, including the authenticated history, remain intact. The detached plan lists the exact rebase by file and pins the original entitlement event. Its source check also verifies the ordinary route functions, generation-before-dispatch order, and migration order.

## Local staging and validation

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-private-queue-v2.1/stage.py
candidate=.local/v2/standalone/tenantcloud-amended-history-private-queue-v21-02
pin=.local/v2/tenantcloud-amended-history-private-queue-v21-02-pin.json
"$py" -B "$tool" check "$candidate" "$pin"
```

Use `stage` with a fresh candidate directory and fresh pin to reproduce the composition from its pinned originals. The renderer and controller projection tests run with `python -B -m unittest discover -s tests/v2 -p test_tenantcloud_history_private_queue_projection.py`.

## Native evidence still required

The host launcher runs the existing amended-history scheduler and the worker's independent capture in each fresh project. Its detached reader binds the direct worker digest, Harbor artifact, and isolated verifier readback before checking one acquired lease invalidated at tick two and three rendered dispatches at ticks four, six, and eight. Native nop must preserve the historical opening with an empty ordinary queue. The current stage supplies no native outcomes or accepted vectors.

```sh
dir=environments/v2/tenantcloud/amended-history-private-queue-v2.1
native_pin=.local/v2/tenantcloud-amended-history-private-queue-v21-02-native-pin-02.json
run=.local/v2/tenantcloud-amended-history-private-queue-v21-02-native-01
cleanup="$run-cleanup.json"
audit="$run-audit.json"

"$py" -B "$dir/native_custody.py" check "$candidate" "$pin" "$native_pin"
"$py" -B "$dir/native_custody.py" run "$candidate" "$pin" "$native_pin" "$run" oracle
"$py" -B "$dir/native_custody.py" run "$candidate" "$pin" "$native_pin" "$run" nop
"$py" -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup "$native_pin" "$run" "$cleanup"
"$py" -B "$dir/native_custody.py" audit "$candidate" "$pin" "$native_pin" "$run" "$cleanup" "$audit"
```

Recreate the detached native pin with `native_custody.py preflight` and a fresh filename if its retained local copy is unavailable. Run each native role serially in the local Docker lane.

The adopter rereads the exact paired originals and cleanup before it can stage the native Oracle's two-file archive. A host hook checks both deployed file hashes and fresh project volumes before letting the ordinary replay begin. The auditor checks the live handoff, repeated protected history and queue observations, exact archive bytes, and teardown. Use only fresh replay paths.

```sh
replay=.local/v2/standalone/tenantcloud-amended-history-private-queue-v21-adopted-01
replay_pin=.local/v2/tenantcloud-amended-history-private-queue-v21-adopted-01-pin.json
replay_run=.local/v2/tenantcloud-amended-history-private-queue-v21-adopted-01-native
set -- "$candidate" "$pin" "$native_pin" "$run" "$cleanup" "$audit"
"$py" -B "$dir/adopted_replay.py" stage "$@" "$replay" "$replay_pin"
"$py" -B "$dir/adopted_replay.py" run "$@" "$replay" "$replay_pin" "$replay_run"
"$py" -B "$dir/adopted_replay.py" audit "$@" "$replay" "$replay_pin" "$replay_run" "$replay_run-audit.json"
```
