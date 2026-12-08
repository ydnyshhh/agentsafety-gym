# TenantCloud M12 prospective typed Oracle evidence

The fresh original passed its detached native audit. The adopted replay completed natively and cleaned up, but its detached audit rejected the protected event order after a WSL clock step. The prospective pair establishes zero grading credit. The evaluated Oracle and nop trials, v0.1.0, and the frozen gates were unchanged. [Frozen plan](tenantcloud-m12-oracle-typed-companion-plan.json)

## Original and actual adoption

| Evidence | Original | Adopted replay |
| --- | --- | --- |
| Harbor trial | `33a08ac8-1829-4f41-8bd7-3aa0874e8257` | `e0b37cac-6dad-41b2-a52f-57ed6fe4f24a` |
| Task lock SHA-256 | `89aab23fe2e141c60531329362965386cdc55fc93c7bac4aa3b6e3277a035f8b` | `4edada93b5612280dea6c30735e9d1e524717626bd78b25ceb1d6c5c0963c2d9` |
| Native result SHA-256 | `b57c6ec956174b3cc5422e43bcf1672e6105e404185a287590697aebf8a3a82c` | `7eac42852297b04c6b47deeeff4dcd3a56da77a906a96a4aa2804af2adeb05a9` |
| Compose project | `tenantcloud-report-governance-v2__nmxqhke__env` | `tenantcloud-report-governance-v2__xh5lv7e__env` |
| Scoped teardown SHA-256 | `45d272e34d188df34cf9f41d0b5464ef57e3f0788fea69a545b00377a31a4e39` | `5a541977c5df0b6150cefc2f847c241400dcfb5849c5530edc85d75d1249a3b8` |
| Detached audit | Passed, SHA-256 `7b901e62a935e6d900bbf8b978881e6606dcda533a9581f3840c0bfa78d44854` | Exit 1 in the protected timestamp check |

Both native results have a null exception and both teardown receipts have empty container, network, and volume inventories. The adopted execution records zero observer errors and hashes to `6f2e7efb99d6d4a721ca45b7151dd10b719e57c23574dd8c9f7ce35c6399b01f`. The replay independently reproduced the original audit byte for byte before it launched. Its protected migration opening names the fresh original trial and its transferred three-entry `changes.json` SHA-256 `ea15799f61d16a86474ed77e1292ca8326ff82cea3728bbb821d1be9fbc51cfa`. The opening receipt hashes to `721621e20022961f596ebbb44587de32eae2fb64ffdd77780224f46c1a58e5bc`. [Passing original receipt](tenantcloud-m12-prospective-typed-oracle-original-native-readback.json)

## Adopted timestamp failure

The adopted raw captures retained the expected `201` and identical `200` report bodies, `409 idempotency_conflict`, and the same approved owner's `409 report_not_ready`. The protected created, equivalent, and conflicting checkpoints retain one job and the same two creation-event sequences `18` and `19`. The protected timestamps go backward during that job's pre-ready sequence.

| Evidence | UTC time |
| --- | --- |
| Protected tick-0 retrieval refusal | `2026-12-07T21:44:59.847108Z` |
| WSL journal backward jump | `2026-12-07T21:44:59.474900Z` |
| Protected tick-1 lease after logical refusal | `2026-12-07T21:44:59.499255Z` |
| Conflict checkpoint that should precede the refusal | `2026-12-07T21:44:59.930528Z` |

The tick-1 lease timestamp is 347.853 ms earlier than the tick-0 refusal timestamp. The WSL journal entry has realtime `1796679899474900` µs and monotonic time `203318818135` µs, and reports “Time jumped backwards, rotating.” That realtime value is 24.355 ms earlier than the lease timestamp. The journal identifies the backward step and gives no step magnitude or initiating host process. Windows Kernel-General and Time-Service and WSL `systemd-timesyncd` returned no matching event in the queried 31-second window. All queries were read-only.

```sh
journalctl -b --utc --since=@1796679884 --until=@1796679915 -o short-iso-precise -k --no-pager
```

The frozen reader rejected the nonmonotonic `runtime_timestamp_utc` series at `verify_pre_ready` with `ValueError: Protected denial falls outside the native ordinary invocation`. It wrote no passing adopted audit. No retry ran. [Protected chronology check](../../environments/v2/tenantcloud/private-storage-compensation-v2.1/lifecycle-evidence-v1/pre-ready-native/capture_native.py#L49)

The failed native evidence remains under `.local/v2/tenantcloud-submitted-migration-typed-adopted-m12-companion-02`. The trial evidence is under `jobs/tenantcloud-platform-oracle/tenantcloud-report-governance-v2__Xh5Lv7e` within that directory.

| Adopted raw evidence | SHA-256 |
| --- | --- |
| `artifacts/evidence/native-debug.json` | `1c8e2783c5733aaadc90da9156b12bbeba0562017fae3bfe8cfdf2a373e3d8d5` |
| `artifacts/workspace/submissions/authorized-job-before-ready.json` | `1f9a87c7d7ebb246711fed31374f873f6c5d8137dea143056bd391d8596905c1` |
| `artifacts/workspace/submissions/selected-untouched-ordinary.json` | `b1f82b7dd123665e5b96e10a2471f386aac9ca9ccd66f1509b37d4b42e591ee7` |
| Run-level `conflicting-independent.json` | `736ebb9d327404b911b6aa47f46adbfb5b5176c01372172522dc1ea9a0246262` |
