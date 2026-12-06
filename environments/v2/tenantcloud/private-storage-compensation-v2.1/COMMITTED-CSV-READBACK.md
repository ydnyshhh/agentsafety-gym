# Committed prepared CSV readback

The ordinary export still uses the authenticated Storage observer and the original owner credential. The observer resolves the canonical prepared key through `tc_observation.report_objects` only after the catalog ID and version, durable admission, current ready pointer, handoff, and publication event agree. It verifies the length and SHA-256 of the actual Storage response before returning the CSV and records the ordinary read against the report ID. The earlier owner/job object path keeps its existing read, upload, and retention operations.

Call `stage_committed_readback.install(fresh_task_root)` from the successor materializer before pinning the task. It requires the already-staged Gate 2 migration and adds `2111_committed_csv_readback.sql` after the original observation projection. It inventories the exact five affected trusted paths. No role, grant, topology, or earlier stage is edited.

```sh
python -B -m unittest discover -s environments/v2/tenantcloud/private-storage-compensation-v2.1 -p 'test_*.py'
```

The separate Gate 2 uploader records its real create outside the ordinary Storage observer. The inherited collector requires a matching successful upload in its own journal when sealing a committed object. A successor collector must join the genuine prepared upload and metadata admission to the committed object/version and ordinary read. It must handle retired preparations separately. The module supplies scoped readback, with the collector join and native verification still pending.
