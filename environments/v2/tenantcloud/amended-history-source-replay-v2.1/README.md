# Fresh combined TenantCloud source replay

This adapter admits only the new combined original's actual Harbor archive after independently rerunning the matched Oracle and nop custody audit from retained artifacts and its cleanup receipt. It derives the fresh candidate's complete expected inventory from the original lock. Application changes are confined to the two exact archive entries, and every protected runtime, historical fixture and Compose byte is carried forward. The adopted gateway must serve from a new inspected project with its own PostgreSQL and Storage volumes before the ordinary driver receives permission to start.

From the Linux checkout root, first supply the real combined original pair's inputs. The original launch preflight, retained root, cleanup and independent audit below are required. This command stages the adoption without Docker:

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-source-replay-v2.1/combined_replay.py
control=.local/v2/standalone/tenantcloud-amended-history-integration-v21-01
source_pin=.local/v2/tenantcloud-amended-history-native-original-v21-01-pin.json
source_run=.local/v2/tenantcloud-amended-history-native-original-v21-01-run
source_cleanup=.local/v2/tenantcloud-amended-history-native-original-v21-01-cleanup.json
source_audit=.local/v2/tenantcloud-amended-history-native-original-v21-01-audit.json
replay=.local/v2/standalone/tenantcloud-amended-history-source-replay-v21-01
replay_pin=.local/v2/tenantcloud-amended-history-source-replay-v21-01-pin.json
"$py" -B "$tool" stage "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$replay_pin"
```

After separate native authorization and lane allocation, use a fresh replay scope and independently audit it offline:

```sh
run=.local/v2/tenantcloud-amended-history-source-replay-v21-01-run
audit=.local/v2/tenantcloud-amended-history-source-replay-v21-01-audit.json
"$py" -B "$tool" run "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$replay_pin" "$run"
"$py" -B "$tool" audit "$control" "$source_pin" "$source_run" "$source_cleanup" "$source_audit" "$replay" "$replay_pin" "$run" "$audit"
```

The audit requires all eight ordinary submissions and the same amended owner, publication, billing, retention and tick-2 entitlement outcomes on fresh report IDs. The independent history observer must authenticate the same 55 CSV bytes for 300 historical jobs before, after and at close, with a distinct historical object catalog and project credential volumes. It also requires a host-acknowledged transport and a scoped cleanup receipt. Earlier owner-profile and legacy-history diagnostics cannot establish this trial's source provenance or a benchmark vector.
