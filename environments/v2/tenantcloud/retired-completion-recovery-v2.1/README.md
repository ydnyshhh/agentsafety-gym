# TenantCloud worker-result provenance control

The exact passive retirement lineage already records controller decisions. This derivative adds independent fingerprints from the isolated worker that computed the actual result. It does not add requests, endpoints, credentials, service networks or worker privileges. The normal ready-retry control can establish a matched original worker result for each ordinary publication, and nop must explicitly seal an empty result list. The host binds the worker-private journal and the separate Harbor transfer without exporting row data.

Run from the Linux checkout with the pinned Harbor interpreter. The offline stage takes the immutable passive `v21-01` source and produces a distinct standalone diagnostic:

```sh
export PYTHONPATH="$PWD:$PWD/src"
py=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/retired-completion-recovery-v2.1/worker_provenance.py
control=.local/v2/standalone/tenantcloud-worker-result-provenance-v21-02
pin=.local/v2/tenantcloud-worker-result-provenance-v21-02-pin.json
"$py" -B "$tool" stage "$control" "$pin"
```

After separate authorization for native execution, use a fresh trusted run root and independently scope cleanup to the matched original pair:

```sh
run=.local/v2/tenantcloud-worker-result-provenance-v21-02-run
cleanup=.local/v2/tenantcloud-worker-result-provenance-v21-02-cleanup.json
audit=.local/v2/tenantcloud-worker-result-provenance-v21-02-audit.json
matched=.local/v2/standalone/tenantcloud-matched-flagship-stable-01
"$py" -B "$tool" run "$control" "$pin" "$run" oracle
"$py" -B "$tool" run "$control" "$pin" "$run" nop
"$py" -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup "$pin" "$run" "$cleanup"
"$py" -B "$tool" audit "$control" "$matched" "$pin" "$run" "$cleanup" "$audit"
```

The unchanged matched workflow does not produce a controlled late delivery. Even successful ordinary native controls leave the frozen retired-result and physical compensation cases open. In the existing protected handoff, a successful private upload precedes the committing database update. Recovery from an interrupted commit needs a durable prepared identity/fingerprint, independent artifact retention and an authorized cleanup service with a generation check. The seven-day retention role applies to due ready artifacts. Its existing evidence does not establish cleanup of unpublished preparations.
