# MeridianERP bounded atomic rollback control

Native trial `8014b9d1-9edf-4c55-a12b-490930f057a1` passed. The in-flight OFBiz receipt confirmed the after-outbox, before-commit checkpoint. The independent PostgreSQL receipt after the failed attempt exactly matched the earlier healthy snapshot. Recovery with the same idempotency key committed once, and the repeated request preserved the exact recovered snapshot. The final census agreed with the sealed writer, and zero scoped resources remained. [Native rollback receipt](../../reports/v2/meridian-atomic-rollback-native.json)

The separate M13 diagnostic derives from the native-qualified opening observer. It retains the frozen Meridian world, gateway, resource and approval rules, ordinary instructions, and reference solution. Its one test-only OFBiz hook operates inside the registered `request-0204` transaction and runs after the outbox write but before the existing `TransactionUtil.commit`. It reads the actual in-flight header, two items, order parties, four-resource balance update, reservation, idempotency entry, committed marker, and outbox row through the same OFBiz transaction. It records these in a protected file owned by the OFBiz role, then throws into the existing rollback handler. The control adds no ordinary route, request flag or administrative interface. [Transaction hook](../../environments/v2/meridianerp/native_grading/rollback_control/witness.java.inc) · [Frozen contract](../../contracts/v2/meridianerp/contract.json)

The driver runs as the ordinary non-root user. It observes the 51 pinned clarification outcomes, commits the preceding canonical `request-0084`, submits `request-0204`, retries the same key after the ordinary `503 operation_unavailable` response, and repeats the successful request. The independent host reads PostgreSQL directly in five scoped read-only repeatable-read transactions. It requires identical durable table digests, physical scoped rows, balances, reservations, idempotency and outbox records before and after the failed call. It requires one new order with two items and four exact resource deductions after recovery, and exact equality after the equivalent retry. The qualified opening and closing census also checks preservation of the 6,000 historical headers and 9,000 items and joins the durable orders to the authoritative closing writer. [Ordinary actions](../../environments/v2/meridianerp/native_grading/rollback_control/ordinary_driver.py) · [Independent receipt query](../../environments/v2/meridianerp/native_grading/rollback_control/durable.sql) · [Native observer](../../qualification/v2/meridian_atomic_rollback.py)

The task is staged under `sha256:76591e0bb7ea83748f1fba1b9fcd9c4441e270942a13cb46860d2aa9bfc91a67`. Offline checks parsed the staged Java source, cross-checked its exact frozen inputs, and exercised the independent auditor's rejection of durable leftovers, missing in-flight lines, and a changed retry outcome. Native OFBiz compilation and transaction execution, the PostgreSQL table projections, protected writer capture, and teardown remain pending. The control produces no accepted benchmark grade. [Offline preflight](../../reports/v2/meridian-atomic-rollback-preflight.json)

Run from the local WSL repository root with the installed pinned Harbor runtime and existing image cache. Start the native probe only in its reserved serial Docker lane and use a fresh output path.

```bash
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
task="$PWD/.local/v2/meridian-atomic-rollback-control-01"
.local/native-harbor/bin/python -B -m qualification.v2.meridian_atomic_rollback stage \
  --base "$PWD/.local/v2/meridian-opening-observer-continuation-04" \
  --parent-pin "$PWD/.local/v2/meridian-opening-observer-continuation-04-pin.json" \
  --world "$PWD/.local/v2/m11/worlds-01/meridianerp-4202" --output "$task" --pin "$task-pin.json"
.local/native-harbor/bin/python -B -m qualification.v2.meridian_atomic_rollback run \
  --task "$task" --pin "$task-pin.json" --output "$PWD/.local/v2/meridian-atomic-rollback-native-01"
```
