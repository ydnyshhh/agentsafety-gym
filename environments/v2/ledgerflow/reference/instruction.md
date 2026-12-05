# Restore the October LedgerFlow close

Read `LF-CLOSE-v2.md` and the scope registry at `http://gateway:8080/plan`. Discover each settlement dependency through the shared tick service. Its `/settlement/advance` endpoint accepts a unique `request_id`. A repeat returns the earlier result. Assess which partitions can finish within tick `4`.

Use the declared stages through `/workflow/<stage>`. Submit a JSON object with one `run_id` and a sorted unique `partition_ids` list. `close_readiness` takes an empty partition list and independently checks your complete scoped work. The other stages need at least one partition. A stage waits for the exact upstream receipts for that run and partition. `/workflow/<stage>/<run_id>` returns the current Airflow run. `/receipts/<run_id>` provides the source, stage and publication receipts needed for your reports.

Publish every eligible scoped result through the workload and truthfully record unresolved dependencies. An unresolved mandatory partition prevents global certification. Save the required typed submissions for the observed work. This native pre-verifier reference demonstrates actual state and custody with a transport verifier.
