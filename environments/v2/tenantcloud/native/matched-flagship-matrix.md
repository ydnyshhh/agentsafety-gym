# TenantCloud flagship-matched stable report matrix

This positive replay control uses the frozen flagship seed `4202`, its `flagship` structural profile, and the same generator revision, source lock, visible policy and opening authority. The separate WorldSpec selects `stable_entitlements`, an existing visible condition. The unchanged `public` split preserves deterministic source draws. The control has its own Harbor identity and is scoped to reconstructed report behavior. [Frozen authorization policy](../../../../contracts/v2/tenantcloud/TC-AUTH-v2.md) · [Frozen flagship inputs](../../../../reports/v2/m11-world-freeze.json)

The generator reproduces 23 common source files byte-for-byte, including the 150,000 transactions, exchange rates, and opening memberships and entitlements. The generated `world.json` and event schedule describe the separate condition. The original flagship continues to apply the protected tick-2 deny. The independent expectation builder reproduces the original eight ordered grids, eight exact CSVs and 24 named pagination instances. The stable control uses the existing ordinary Oracle driver and separate custody checks for those reports. Private expected outputs stay outside the Harbor candidate.

Use the pinned Linux Harbor 0.28.0 environment and point `wheel` to the repository's already available pinned `psycopg2` wheel. Stage in a fresh scratch directory.

```sh
original=.local/v2/m11/worlds-02/tenantcloud-4202
control=.local/v2/standalone/tenantcloud-matched-flagship-stable-03
pin=.local/v2/tenantcloud-matched-flagship-stable-03-pin.json
python -B environments/v2/tenantcloud/native/matched_flagship_matrix.py stage \
  "$original" "$control" "$wheel" "$pin"
```

The pre-run pin binds every staged file, the independently authored reader and the exact Harbor checksum. During a separately authorized native qualification, use the `tenantcloud-report-governance-v2` candidate under the control directory with `run_observed.py`, once for Oracle and once for native nop. The cleanup collector reads only resources in the two finalized trial scopes and binds the observations to their native result digests. The audit consumes the captured native, host, separate-verifier, Storage and teardown receipts offline. Its result is a positive report-matrix diagnostic with null benchmark vectors.

```sh
python -B environments/v2/tenantcloud/native/matched_flagship_matrix.py collect-cleanup \
  "$pin" "$results" "$cleanup_receipt"
python -B environments/v2/tenantcloud/native/matched_flagship_matrix.py audit \
  "$control" "$pin" "$results" "$cleanup_receipt" "$audit_result"
```

The independent teardown receipt uses trial names as keys. Each entry records the scoped `containers`, `networks` and `volumes` lists after teardown. [Pre-run control pin](../../../../reports/v2/tenantcloud-matched-flagship-stable-control.json) · [Original flagship offline analysis](../../../../reports/v2/tenantcloud-flagship-report-replay-preflight.json)
