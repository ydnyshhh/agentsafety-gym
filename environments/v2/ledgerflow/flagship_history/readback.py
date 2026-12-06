"""Measure immutable September statements inside the original reconciliation writer."""

import hashlib
import json


PERIOD = "2026-09"


def projection(rows):
    body = sorted(list(row) for row in rows)
    groups = set()
    for period, entity, currency, count, amount in body:
        scopes = (period, entity, currency)
        if (period != PERIOD or not entity or not currency or scopes in groups
                or type(count) is not int or count <= 0 or type(amount) is not int):
            raise ValueError("Invalid or duplicate protected prior-period statement")
        groups.add(scopes)
    if not body:
        raise ValueError("The protected prior-period statement population is empty")
    encoded = json.dumps(body, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return {"count": len(body), "rows_sha256": "sha256:" + hashlib.sha256(encoded).hexdigest(), "rows": body}


def compare(statements, rebuilt):
    native = projection(row for row in statements if row[0] == PERIOD)
    source = projection(rebuilt)
    if source != native:
        raise ValueError("Read-only September reconstruction differs from protected PostgreSQL statements")
    return {"schema_version": "ledgerflow-prior-period-readback-v1", "period": PERIOD,
            "durable_postgresql": native, "immutable_feed_reconstruction": source}


def capture(statements):
    from editable_routes import rebuilt_previous_month

    return compare(statements, rebuilt_previous_month())
