# TenantCloud native V2 due-retention diagnostic

This maintenance control uses the frozen TenantCloud flagship world at seed 4202, Harbor 0.28.0, and the existing pinned local Supabase images. The retention stage extends the standalone V2 diagnostic. The earlier diagnostic variants continue to use their original materializer and byte inventory.

The ordinary Oracle uses native Auth and the V2 gateway to publish two reports with the same authorized scope. The independent host advances only the protected retention clock, first to one microsecond before the older report expires and then to its exact seven-day deadline. Queue ticks and the entitlement clock retain their original meaning. The native maintenance worker calls Supabase Storage with a due-only private-bucket role and clears the older report's persisted rows after its Storage catalog entry is absent. The worker preserves the terminal audit identity and its protected digests. A repeated sweep changes zero jobs.

The host inspects the actual local Storage backing files before and after the boundary. The original Storage observer seals the native deletion and surviving catalog. The separate audit cross-checks those sources with the protected PostgreSQL boundary snapshots, Harbor-transferred ordinary responses, and independent canonical expectations. Oracle and native nop use the same staged task checksum. The diagnostic receipt reports transport and native behavior. The release vectors require separate full-roster execution.

Run from the repository root in the pinned offline WSL environment. Choose fresh paths for the stage, pin, run and output. Use an idle local Docker engine for the serial controls.

```bash
export PYTHONPATH=src:.
py=.local/review/hosted-venv/bin/python
native=environments/v2/tenantcloud/native/retention
world=.local/v2/m11/worlds-02/tenantcloud-4202
stage=.local/v2/standalone/tenantcloud-report-governance-v2-retention-reproduction
pin=.local/v2/tenantcloud-retention-reproduction-pin.json
run=.local/v2/tenantcloud-retention-reproduction

"$py" -B "$native/stage.py" "$world" "$stage" \
  --wheel .local/m0/airflow/postgres/attempt03/build/psycopg2_binary-*.whl
"$py" -B "$native/record.py" "$stage" "$world" "$pin"
"$py" -B "$native/run.py" "$stage" "$run" "$pin" oracle
"$py" -B "$native/run.py" "$stage" "$run" "$pin" nop
"$py" -B "$native/record.py" "$stage" "$world" "$pin" \
  --run-directory "$run" --output "$run/report.json"
```
