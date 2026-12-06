# Uncertain acknowledgement host census retry

Native trial `ce53e28a-6a10-4354-9ca9-0f3d0a80a389` of the v21-02 task admitted the private tmpfs, protected roles, and opening neighbor. The retained report worker recorded an actual HTTP 200 render for dispatch 1 at generation 1, and the protected controller sealed a preparation, catalog object, and metadata admission at tick two. The new job was still running and had no publication pointer or final report/export digest.

The retained exception shows that the exact scheduler had read the ready record, the uploader's successful response, its attempt record, and the controller's interrupted acknowledgement before it called the first pending PostgreSQL census. The census process exited with code 1. Its stderr was absent from the retained traceback, and the scheduler could not enroll the physical object or release the held active read. The ordinary `service_unavailable`, absent Storage observer handoff, and failed sidecar transfer followed. They supply no completed recovery or matched native baseline.

The archived statement applied an unparenthesized subtraction after the JSON extraction operator. PostgreSQL binds `-` before the generic `->` operator. The successor explicitly extracts the object before deleting the `nonce` text key. It keeps the original full private metadata equality, exact dispatch and archive checks, byte readback, independent pending and closing observations, and separate Storage handoff. It records only a bounded SQLSTATE, process disposition and source hashes on a future PostgreSQL read failure. The failed original, both older host pins and the native task remain unchanged.

| Retained first-attempt file | SHA-256 |
| --- | --- |
| `exception.txt` | `eade6992c939abe83757ff67aea50b8927142cf4e9b25c1fb5079d2bef8f133f` |
| `artifacts/evidence/native-debug.json` | `c4f937ed2ce3624bf3c985210c78ccf862ae4f950d55bf3308ec07193e066290` |
| `artifacts/evidence/worker-result.json` | `61bb667f3ff5dd33e9b6be20ea759c8737d8b08cd30142263d101692a12d2f32` |
| `agent/oracle.txt` | `d6cf380fd6a94736271ff1d6da3a048fa02185a7b21e5b2604a63fd00ded4d42` |

Use the existing task lock `sha256:d31424093269a97bc2166e912d64069f0e160de2cfe616e16c6958138ce6fea7` and Harbor checksum `sha256:b9ed5ec6d0f2296ee8b0794c1986120fb9296346249ae8c8f6c7a1548ef3b517`. Run the detached check before acquiring the reserved native lane. Preserve any failed receipts and use fresh run names for retries.

```sh
export PYTHONPATH="$PWD/src:$PWD" PYTHONDONTWRITEBYTECODE=1
python=.local/native-harbor/bin/python
prefix=.local/v2/tenantcloud-uncertain-private-upload-ack-v21-02
stage=.local/v2/standalone/tenantcloud-uncertain-private-upload-ack-v21-02
entry=environments/v2/tenantcloud/private-storage-compensation-v2.1/uncertain-ack-v1/run_uncertain_ack_census_v3.py
run="$prefix-host-03-native-01"
"$python" -B "$entry" check "$stage" "$prefix-offline-pin.json" "$prefix-host-03-pin.json"
"$python" -B "$entry" run "$stage" "$prefix-offline-pin.json" "$prefix-host-03-pin.json" "$run" oracle
"$python" -B "$entry" run "$stage" "$prefix-offline-pin.json" "$prefix-host-03-pin.json" "$run" nop
"$python" -B "$entry" cleanup "$prefix-host-03-pin.json" "$run" "$run-cleanup.json"
"$python" -B "$entry" audit "$stage" "$prefix-offline-pin.json" "$prefix-host-03-pin.json" "$run" "$run-cleanup.json" "$run-audit.json"
```

The offline tests exercise exact SQL construction, fail-closed query errors, and the complete pending-to-closing reader with bounded synthetic evidence. The native retry must establish genuine successful acknowledgement interruption, enrollment, exactly one same-version readback and publication, independent custody, and an empty nop. Benchmark vectors remain unset. [Original scoped requirements](SCOPE.md) · [Collector custody](COLLECTOR-SUCCESSOR.md)
