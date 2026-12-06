# Untouched stable ordinary wire companion

The companion binds the actual seed-4202 stable native nop and keeps the same stable application and service bytes in a fresh scope. It records exact successful report response bodies and JSON page envelopes, private CSV bytes and metadata, and the declared typed controls. It retains the historical Oracle and nop artifacts under their existing identities.

Run from the WSL checkout with the installed Harbor interpreter. Only `run` uses the exclusive native Docker lane.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/native/stable-untouched/control.py
d=.local/v2
name=tenantcloud-stable-untouched-nop-origin-02
control="$d/standalone/$name"
pin="$d/$name-pin.json"
run="$d/$name-native-01"

# Stage only when the detached candidate and pin are absent.
"$py" -B "$tool" stage "$control" "$pin"
"$py" -B "$tool" check "$control" "$pin"
"$py" -B "$tool" run "$control" "$pin" "$run"
"$py" -B "$tool" audit "$control" "$pin" "$run" "$run-audit.json"
```

The fresh ordinary reference is launched as Oracle to exercise the routes. Its preflight, live unadopted application readback, ordinary artifacts, protected state, and scoped teardown are bound to the original nop's identity, with their own distinct native identities. The retained nop still establishes an empty ordinary episode. The no-complements union and benchmark vectors remain unset.

The earlier `01` pin was never run. Use `02`, whose detached reader requires the full raw page roster and validates each submitted request against the preceding cursor.
