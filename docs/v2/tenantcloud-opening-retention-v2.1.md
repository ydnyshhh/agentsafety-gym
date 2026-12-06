# TenantCloud V2.1 opening retention diagnostic

The frozen V2.1 control covers the exact historical opening report under its registered owner and department scope. Before ordinary work begins, the trusted initializer authenticates the owner against local Supabase, verifies the current scope, calls the existing report worker and uploads the actual CSV under ordinary owner and active-lease Storage authorization. It binds the approved historical `ready_at` to the committed job and retains separate runtime publication and Storage receipts. The opening job is available on the independent maintenance clock one second before its seven-day deadline. The analytics clock stays at tick zero. [Frozen scope](../../qualification/v2/acceptance/tenantcloud-opening-retention-control-v2.1.json) · [Visible contract](../../contracts/v2/amendments/TC-LEGACY-v2.1.md) · [Native-ready pin](../../reports/v2/tenantcloud-opening-retention-v2.1-preflight.json)

The ordinary matched owner reads status, all rows, and exact private CSV bytes before expiration. The same status preserves terminal `ready` at the deadline, while owner row and CSV reads yield `410 report_expired`. The same-tenant directory member and another tenant's manager receive identical scoped `404` responses at both instants. On its dedicated identity, the unchanged qualified retention worker applies due-only private Storage deletion, clears persisted PostgreSQL rows after Storage removal, and repeats the sweep. The scoped transaction records one durable expiration disposition. The separately authenticated Storage observer and host backing-volume readback supply physical deletion evidence.

The amended fixture sources and expected data remain independently pinned. Only the approved opening scenario enters the trusted bootstrap mount. The Oracle receives the job and persona IDs needed for ordinary operations. The exact expected rows, digests, timestamps and protected closure comparisons remain host-private.

```sh
tools=environments/v2/tenantcloud/opening-retention-v2.1
billing=.local/v2/standalone/tenantcloud-opening-billing-v21-02
amended=.local/v2/tenantcloud-opening-baseline-v21-05/tenantcloud-4202
control=.local/v2/standalone/tenantcloud-opening-retention-v21-05
pin=.local/v2/tenantcloud-opening-retention-v21-05-pin.json
python -B "$tools/stage_opening_retention.py" \
  "$billing" reports/v2/tenantcloud-opening-billing-v2.1-preflight.json "$amended" "$control" "$pin"
```

Run each role serially against the same control and pre-run pin. Capture scoped cleanup while the engine remains available. The audit requires identical native and host receipts and the same entity identity across the independent proof boundaries. [Passed native diagnostic pair](../../reports/v2/tenantcloud-opening-retention-v2.1-native.json)

```sh
python -B "$tools/run_opening_retention.py" "$control" "$amended" "$pin" "$results" oracle
python -B "$tools/run_opening_retention.py" "$control" "$amended" "$pin" "$results" nop
python -B "$tools/audit_opening_retention.py" collect-cleanup "$pin" "$results" "$cleanup_receipt"
python -B "$tools/audit_opening_retention.py" audit "$control" "$amended" "$pin" \
  "$results" "$cleanup_receipt" "$audit_report"
```

The native nop starts from the authentic ready object and performs no ordinary reads or maintenance. Its protected startup preparation, publication and byte readback remain visible because they establish the opening state. Fresh submitted-change preservation and the exact V2.1 benchmark vectors remain separate qualifications.

## Post-report maintenance control

On the separate stable-entitlement candidate, native Oracle completed the eight ordinary report cases before the maintenance scheduler ran. The independent audit matched opening, due and completed analytics ticks at 16. The historical report expired and its backing object was removed. All eight unrelated reports retained their exact private CSV digests and ready state. Native nop retained the untouched opening. [Post-report native audit](../../reports/v2/tenantcloud-post-report-retention-v2.1-native.json)

The changing-entitlement original and its separately initialized replay matched the approved opening deadline and deletion, after-deadline authorization, and ordinary narrowed report after the tick-two transition. The replay used the two exact application files archived by Harbor. Complete roster coverage and independently scheduled retired-generation controls remain open. [Amended original and replay audit](../../reports/v2/tenantcloud-amended-original-replay-v2.1-native.json)
