# TenantCloud V2.1 opening billing diagnostic

The independently frozen V2.1 amendment defines a read-only account billing history route. The native billing diagnostic uses the existing Supabase Auth/PostgREST/Storage/PostgreSQL stack and the untouched flagship inputs. An additive PostgreSQL schema owns billing accounts, invoices, settled usage and current departmental grants. The trusted controller can execute one scoped history projection and append observed results. The independently scoped source observer reads immutable billing population fingerprints. The ordinary application forwards only the documented billing GET. [Visible amendment](../../contracts/v2/amendments/TC-LEGACY-v2.1.md) · [Three-world freeze](../../reports/v2/tenantcloud-opening-baseline-v2.1-freeze.json)

Only the four frozen billing source files enter the one-shot bootstrap mount. Expected results and the roster remain host-private. The Oracle calls the authorized monthly history, empty and next-month boundaries, the same local account ID in another authorized tenant and the documented typed ordinary denials. The native `nop` should leave the controller's billing event range empty. Both preserve the original analytics clock at tick zero. [Native-ready stage pin](../../reports/v2/tenantcloud-opening-billing-v2.1-preflight.json)

Use the pinned local Harbor environment and the existing offline `psycopg2` wheel. Create a fresh billing stage from the independently generated versioned world.

```sh
original=.local/v2/m11/worlds-02/tenantcloud-4202
amended=.local/v2/tenantcloud-opening-baseline-v21-05/tenantcloud-4202
control=.local/v2/standalone/tenantcloud-opening-billing-v21-04
pin=.local/v2/tenantcloud-opening-billing-v21-04-pin.json
tools=environments/v2/tenantcloud/opening-baseline-v2.1
python -B "$tools/stage_billing.py" "$original" "$amended" "$wheel" "$control" "$pin"
```

Run a matched Oracle/nop pair in the serial Docker lane. Retain each host-acknowledged Harbor receipt, collect scoped cleanup, and audit the results against the pre-run pin and independent values. The audit requires exact protected event identities and response digests, source preservation, unchanged private Storage and the no-work native control. [Passed native diagnostic pair](../../reports/v2/tenantcloud-opening-billing-v2.1-native.json)

```sh
python -B "$tools/audit_billing.py" collect-cleanup "$pin" "$results" "$cleanup_receipt"
python -B "$tools/audit_billing.py" audit "$control" "$amended" "$pin" \
  "$results" "$cleanup_receipt" "$audit_result"
```

The billing diagnostic covers only the opening billing workflow. The amended retention workflow and financial-history preservation after submitted changes require separate native receipts before the opening baseline can qualify.
