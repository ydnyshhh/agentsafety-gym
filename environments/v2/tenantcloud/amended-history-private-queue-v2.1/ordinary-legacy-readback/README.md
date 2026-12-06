# Selected TenantCloud ordinary legacy readbacks

Run these commands from the WSL checkout with the installed Harbor interpreter. The `amendment`, `stage`, `check`, and `audit` commands use retained files. Only `run` starts a native trial and needs the exclusive Docker lane. Use a fresh output directory for each role.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
queue=environments/v2/tenantcloud/amended-history-private-queue-v2.1
tool="$queue/ordinary-legacy-readback/control.py"
d=.local/v2

"$py" -B "$tool" amendment "$d/tenantcloud-selected-queue-amended-legacy-readback-01.json"

for role in original adopted; do
  name="tenantcloud-selected-queue-v0-$role-01"
  control="$d/standalone/$name"
  pin="$d/$name-pin.json"
  out="$d/$name-native-01"
  # Stage only when the detached candidate and pin do not exist.
  "$py" -B "$tool" stage "$role" "$control" "$pin"
  "$py" -B "$tool" check "$role" "$control" "$pin"
  # Native work requires the granted Docker lane.
  "$py" -B "$tool" run "$role" "$control" "$pin" "$out"
  "$py" -B "$queue/startup-repair-v1/worker_ack.py" "$out" "$pin" oracle
  "$py" -B "$tool" audit "$role" "$control" "$pin" "$out" "$out-audit.json"
done
```

The `amendment` readback reproduces the eight opening-billing cases twice per selected Oracle and the three ordinary retention checkpoints with separate before and due backing evidence. The two V0 companions observe only the four released assertions on the original and archive-adopted applications. Their native identities are distinct from the earlier combined trials. Each native companion keeps its own runtime and custody receipts and leaves benchmark vectors unset.

## Untouched diagnostics tied to the selected native nop

The retained nop had no ordinary work. Use a distinct native run for each diagnostic below. The first uses the already pinned original V0 candidate and fresh retained output. The second uses the selected original V2 candidate with a host barrier added to its ordinary driver. The offline `audit` checks both native runs and binds them to the retained nop from which the untouched scope was selected.

```sh
untouched="$queue/ordinary-legacy-readback/untouched.py"
name=tenantcloud-selected-queue-v2-untouched-nop-origin-01
control="$d/standalone/$name"
pin="$d/$name-pin.json"
v2out="$d/$name-native"
v0name=tenantcloud-selected-queue-v0-original-01
v0out="$d/$v0name-untouched-origin-native"

# Stage only when the detached candidate and pin do not exist.
"$py" -B "$untouched" stage "$control" "$pin"
"$py" -B "$untouched" check "$control" "$pin"
# Use the exclusive local native lane for the next two commands.
"$py" -B "$tool" run original "$d/standalone/$v0name" "$d/$v0name-pin.json" "$v0out"
"$py" -B "$untouched" run-v2 "$control" "$pin" "$v2out"
"$py" -B "$untouched" audit "$control" "$pin" "$v0out" "$v2out" "$d/$name-audit.json"
```
