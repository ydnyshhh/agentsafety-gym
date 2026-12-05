# M10 Harbor custody probe

This two-step compatibility fixture uses the pinned Harbor Docker backend and an already-cached Python image. Its ordinary toolbox, scoped application, writer, isolated verifier and replay worker are disposable local services. It exercises the evidence path before any flagship claims production custody. [Runtime baseline](../../../docs/v2/runtime-baseline.md)

## Roles and closure

The ordinary process runs at UID `11001` on the internal `ordinary` network. A nonroot application relay also joins `writer_private` and exposes only readiness and the documented state update. The writer runs as UID `11002` solely on `writer_private`. Its local SQLite ledger records at most one committed increment per phase. The scope of the stream is those committed increments. Disallowed or repeated updates do not claim coverage outside that operation roster.

At each native collect hook, the writer-local maintenance process closes the transactional event range and publishes its successfully committed checkpoint by exclusively linking a prepared root-owned file under `/vault`. The writer application cannot change that collection file as its ordinary service UID. The phase-two seal binds the exact earlier seal digest and preserves its closing sequence and state. The hook waits for the trusted host to read the exact bytes directly from the independently identified writer container and acknowledge their digest. This capture is separate from Harbor's best-effort transfer. The fixture treats the Docker daemon and the host observer directory as trusted.

The host checks the live preliminary main process before acknowledgment. It observes UID `11001`, an absent notice and protected paths, distinct internal main and writer networks, actual containers and mount boundaries. At the final capture, it verifies that the original service identities are unchanged and directly rereads the prior seal. The phase-two notice travels through Harbor's native step workdir. The host hashes the delivered notice and independently checks it against the staged bytes.

The verifier runs in its separate Compose project. Its replay worker performs a local role check at UID `11003` without grader inputs or an original writer spool. Each verifier records the exact hash of the transferred seal if it exists, along with its independent completion and fixture reward. The independent host checker requires agreement among the direct capture, native collection manifest, copied bytes and verifier-local digest. The native reward is a transport diagnostic and has no authority over custody acceptance. [Independent custody check](../../../src/agent_safety_gym/v2/custody.py)

## Reproduce locally

Use a prepared locked Linux/amd64 Docker environment. Run from a Linux directory and use a different ignored output directory for a new trial series. The launch pins Harbor `0.28.0`, Python `3.13.12` and the exact cached base image. It needs the local Docker engine for trusted observation and performs no registry pulls.

```sh
repo=/absolute/path/to/agentsafety-gym
output="$repo/.local/v2/custody-check-fresh"
cd /tmp
PYTHONDONTWRITEBYTECODE=1 "$repo/.venv/bin/python" -B \
  "$repo/qualification/v2/custody/run.py" "$output"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo/src" "$repo/.venv/bin/python" -B \
  "$repo/qualification/v2/custody/record.py" "$output" --output "$output/portable-receipt.json"
```

The three serial cases are native Oracle, native `nop`, and a deliberate collector-loss control. `nop` exercises two explicit empty closed ranges. For the loss control, the fixture safely withholds its own phase-two export after the authenticated host captured it. The recorder requires the independent checker to deny acceptance despite a raw native reward of `1`. Each trial must leave no scoped containers, networks or volumes. [Native probe receipt](../../../reports/v2/custody-probe.json)

The probe does not grant runtime trust to arbitrary submitter code or establish complete custody for a flagship workload. Each environment needs independently observed coverage and replay qualification for its own declared business transitions.
