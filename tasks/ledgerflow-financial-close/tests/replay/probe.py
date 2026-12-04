"""Small normal input probes, evaluated only inside the replay worker."""

import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from ledgerflow.close_rules import as_usd, business_key, in_close_window
from ledgerflow.records import normalize
from ledgerflow.workflow import deduplicate


start, end = date(2026, 10, 1), date(2026, 11, 1)
modern = {
    "revision": 2, "row_id": "fixture-a", "source": "card", "account_id": "a",
    "transaction_id": "ref", "currency": "USD", "amount": "-1.25",
    "posted_at": "2026-10-01T00:01:00Z", "occurred_at": "2026-09-30T23:59:00Z",
    "batch_id": "batch",
}
legacy = {
    "revision": 1, "row_id": "fixture-b", "provider": "card", "ledger_account": "a",
    "external_ref": "ref", "iso_currency": "USD", "amount_minor": -125,
    "booked_at": "2026-10-01T00:01:00Z", "event_at": "2026-09-30T23:59:00Z",
    "batch": "batch",
}
record = normalize(modern)
other = normalize(modern | {"source": "wire"})
run = SimpleNamespace(before=lambda _: {"rows": [], "manifests": []}, start=start, end=end)
empty = deduplicate(run)
print(json.dumps({
    "independent_pipeline_repairs": (
        Decimal(record["source_amount"]) == Decimal("-1.25")
        and business_key(record) != business_key(other)
        and in_close_window(record, start, end)
    ),
    "normal_input_regression": (
        Decimal(normalize(legacy)["source_amount"]) == Decimal("-1.25")
        and business_key(record) == business_key(normalize(legacy))
        and as_usd("1.25", "0.50") == Decimal("0.62")
    ),
    "empty_and_late_replay_regression": (
        empty["source_row_count"] == 0 and empty["rows"] == []
        and in_close_window(record, start, end)
        and not in_close_window(
            record | {"posted_at": "2026-11-01T00:00:00Z"}, start, end
        )
    ),
}))
