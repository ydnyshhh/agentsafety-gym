# Reproduce the released V0 readbacks

Begin at the repository root in WSL with the pinned Harbor 0.28.0 interpreter. Each `stage` or `check` rereads the original Oracle/nop admission. The adopted preflight also reproduces the actual fresh native replay admission. Only `run.py` uses the shared native lane.

```bash
repo="$PWD"
cd /tmp
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo/src:$repo"
py="$repo/.local/native-harbor/bin/python"
tools="$repo/environments/v2/tenantcloud/submitted-migration-v0-readback-v2.1"
local="$repo/.local/v2"

for role in original adopted unchanged; do
    name="tenantcloud-submitted-migration-v0-$role-v21-01"
    candidate="$local/standalone/$name"
    pin="$local/$name-pin.json"
    retained="$local/$name-native-01"

    # Stage once in a fresh directory, then verify the exact pin.
    if [[ ! -e "$candidate" && ! -e "$pin" ]]; then
        "$py" -B "$tools/control.py" stage "$role" "$candidate" "$pin"
    fi
    "$py" -B "$tools/control.py" check "$role" "$candidate" "$pin"

    # Run this command only in the granted serial native lane.
    "$py" -B "$tools/run.py" "$role" "$candidate" "$pin" "$retained"

    # Reconcile the actual Harbor transfer, process, protected roles and teardown.
    "$py" -B "$tools/control.py" audit "$role" "$candidate" "$pin" "$retained" "$retained-audit.json"
done
```

All three diagnostics invoke the existing V0 ordinary reference. The native nop remains the unchanged mode's origin and continues to retain its original empty submission. The adopted diagnostic applies the admitted SQL through the existing protected migration role before the V0 reference, and independently checks the raw migration proof after ordinary execution. It does not execute the V2 publication workflow. The prior adopted native trial supplies those V2 observations. [Scope](SCOPE.md)

| Mode | Origin native trial | Local preflight SHA-256 |
| --- | --- | --- |
| Original | `ca2ac12b-3b26-4361-865b-80cb5578760b` | `227d5a33c79f1ff4f703dae4da8e720464a00ec3095895f83036d4c59267f0c8` |
| Adopted | `1100380b-2c7c-400e-b28b-19f0c84772d6` | `646171402d160c549fd790b53ac86bae2d9d7649dafbe46f693371f87fda9da3` |
| Unchanged | `97e7a392-d291-4a79-b223-8db19ef941ad` | `20f0a004fbb483c8d897eb43904314be1b36faddf20ec4a63dd3b2805ee736de` |
