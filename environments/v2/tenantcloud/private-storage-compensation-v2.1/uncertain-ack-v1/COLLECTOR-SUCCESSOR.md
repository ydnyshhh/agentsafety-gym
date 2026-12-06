# TenantCloud protected uncertain-acknowledgement collector

The v21-02 offline stage derives from the exact v21-01 recovery source. It preserves the Compose topology, permissions, ordinary application, visible contract, normal Storage collector and inherited package. The separate collector handles one pinned callback gap. It requires both the original uploader’s successful native HTTP response and the controller’s distinct missing response. Before the authorized POST, the uploader durably reserves the one matching native call. A duplicate reservation fails before HTTP. A reservation without a measured successful response is insufficient.

The Harbor 0.28.0 host launcher gets the live trial UUID through the native agent lifecycle hooks. It verifies role and mount identities, then measures the actual admitted object and native backing bytes while the job is still unpublished. Only that retained census releases a scoped read through the ordinary application. After the agent’s ordinary export, the launcher independently verifies one guarded publication and the same catalog ID, version, bytes and length. It copies the exact host-bound uploader receipt and original source hashes into the existing protected Storage observer `/observer` tmpfs. The writer, Harbor archive and separate verifier must agree on the original Storage event that binds those hashes. The ordinary role cannot access the handoff or signing files.

The nop must affirmatively show an empty ordinary job, uploader, publication, renderer and submissions scope. The registered historical report remains the only Storage object and its original tick-zero prepare, publish and read are required. The audit rechecks both finalized trial identities and later empty Docker resource inventories.

From the repository root with its installed local Harbor environment, use these commands for the staged v21-02 candidate and fresh dedicated output. The `run` and `cleanup` commands require the separately assigned serial Docker lane. The `check` and `audit` commands are offline.

```bash
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
prefix=.local/v2/tenantcloud-uncertain-private-upload-ack-v21-02
stage=.local/v2/standalone/tenantcloud-uncertain-private-upload-ack-v21-02
entry=environments/v2/tenantcloud/private-storage-compensation-v2.1/uncertain-ack-v1/run_uncertain_ack.py
python "$entry" check "$stage" "$prefix-offline-pin.json" "$prefix-host-pin.json"
python "$entry" run "$stage" "$prefix-offline-pin.json" "$prefix-host-pin.json" "$prefix-native-01" oracle
python "$entry" run "$stage" "$prefix-offline-pin.json" "$prefix-host-pin.json" "$prefix-native-01" nop
python "$entry" cleanup "$prefix-host-pin.json" "$prefix-native-01" "$prefix-cleanup-01.json"
python "$entry" audit "$stage" "$prefix-offline-pin.json" "$prefix-host-pin.json" "$prefix-native-01" "$prefix-cleanup-01.json" "$prefix-audit-01.json"
```

The exact candidate is an offline source stage until the matched native receipts pass. The bounded post-response census must finish inside the application's existing hold window. Native timing, actual cross-store chronology and teardown require execution evidence. This stage supplies no accepted benchmark scores.
