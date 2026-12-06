"""Exercise the rollback observer's acceptance boundaries with offline audit fixtures."""

from copy import deepcopy
from decimal import Decimal
import json
import unittest

from qualification.v2 import meridian_atomic_rollback as rollback


def order(uid, amounts, resources, ordinal):
    return rollback.request(uid) | {"order_id": f"v2-{uid}", "receipt_id": f"meridian-v2-commit-{ordinal}", "sequence": ordinal,
                                    "facility_id": "f1", "supplier_id": "s1", "department_id": "d1", "reservations": resources,
                                    "amount_usd_cents": sum(amounts), "lines": [{"product_id": f"p{index}", "line_usd_cents": value,
                                                                                 "quantity": 2} for index, value in enumerate(amounts, 1)]}


def snapshot(opening, orders):
    tables = {key: [count, str(len(orders)) * 64] for key, count in (("headers", 10 + len(orders)),
              ("items", 20 + sum(len(item["lines"]) for item in orders)), ("roles", 30 + 2 * len(orders)))}
    state = {"tables": tables, "server_started_at": "same-database", "scoped_headers": {}, "scoped_items": {}, "scoped_roles": {},
             "records": {"ledger": {"resource-revisions": opening["resource_revisions"]}}}
    balances = opening["opening_balances"]
    for row in orders:
        identifier = row["order_id"]
        remaining = rollback.funds(balances, row)
        event = row | {"remaining_before": balances, "remaining_after": remaining}
        state["scoped_headers"][identifier] = json.dumps({"order_id": identifier, "external_id": row["request_id"],
            "origin_facility_id": row["facility_id"], "grand_total": row["amount_usd_cents"] / 100,
            "order_type_id": "PURCHASE_ORDER", "currency_uom": "USD", "status_id": "ORDER_APPROVED"})
        state["scoped_items"][identifier] = [json.dumps({"order_id": identifier, "order_item_seq_id": f"{index:05d}",
            "order_item_type_id": "PRODUCT_ORDER_ITEM", "status_id": "ITEM_APPROVED", "product_id": line["product_id"],
            "quantity": line["quantity"], "unit_price": line["line_usd_cents"] / (100 * line["quantity"])})
            for index, line in enumerate(row["lines"], 1)]
        state["scoped_roles"][identifier] = rollback.role_map(row)
        state["records"].setdefault("reservation", {})[identifier] = {"order_id": identifier, "resources": row["reservations"]}
        state["records"].setdefault("idempotency", {})[row["idempotency_key"]] = event
        state["records"].setdefault("committed", {})[row["request_id"]] = event
        state["records"].setdefault("outbox", {})[f"{row['sequence']:05d}"] = event
        balances = remaining
    state["records"]["ledger"]["balances"] = balances
    return state


class MeridianRollbackAuditTests(unittest.TestCase):
    def setUp(self):
        first = order(rollback.HEALTHY, [20], {"budget": 20}, 1)
        second = order(rollback.FAULT, [40, 60], {"budget": 100, "stock1": 2, "stock2": 2, "capacity": 4}, 2)
        self.target = {"orders": {rollback.HEALTHY: first, rollback.FAULT: second}, "expected_opening_headers": 10,
                       "expected_opening_items": 20, "opening_balances": {"budget": 500, "stock1": 8, "stock2": 8, "capacity": 12},
                       "resource_revisions": {"budget": "opening"}}
        self.snapshots = {phase: snapshot(self.target, rows) for phase, rows in zip(rollback.EXPECTED_PHASES,
                          ([], [first], [first], [first, second], [first, second]), strict=True)}
        current = self.snapshots["recovered"]
        identifier = second["order_id"]
        self.witness = {"schema_version": "meridian-ofbiz-rollback-witness-v1", "checkpoint": rollback.CHECKPOINT,
            "header": json.loads(current["scoped_headers"][identifier], parse_float=Decimal),
            "items": [json.loads(raw, parse_float=Decimal) for raw in current["scoped_items"][identifier]],
            "roles": current["scoped_roles"][identifier], "reservation": current["records"]["reservation"][identifier],
            "balances": current["records"]["ledger"]["balances"], "idempotency": current["records"]["idempotency"][second["idempotency_key"]],
            "committed": current["records"]["committed"][second["request_id"]], "outbox": current["records"]["outbox"]["00002"]}
        self.ordinary = {phase: {"status": 200, "payload": {key: row[key] for key in ("request_id", "order_id", "receipt_id", "amount_usd_cents")}}
                         for phase, row in (("healthy", first), ("recovered", second), ("repeated", second))}
        self.ordinary["rolled-back"] = {"status": 503, "payload": {"error": "operation_unavailable"}}

    def test_accepts_the_bounded_shape_and_withholds_partial_rollback(self):
        self.assertEqual(len(rollback.audit(self.target, self.snapshots, self.witness, self.ordinary)), 2)
        for field in ("records", "tables", "scoped_items"):
            with self.subTest(field=field):
                captures = deepcopy(self.snapshots)
                captures["rolled-back"][field]["unexpected"] = "unrelated drift"
                with self.assertRaisesRegex(ValueError, "left a durable write"):
                    rollback.audit(self.target, captures, self.witness, self.ordinary)

    def test_fails_without_an_exact_inflight_receipt_and_equivalent_retry(self):
        incomplete = deepcopy(self.witness)
        incomplete["items"].pop()
        with self.assertRaisesRegex(ValueError, "in-flight reads"):
            rollback.audit(self.target, self.snapshots, incomplete, self.ordinary)
        self.ordinary["repeated"] = {"status": 503, "payload": {"error": "operation_unavailable"}}
        with self.assertRaisesRegex(ValueError, "retry equivalently"):
            rollback.audit(self.target, self.snapshots, self.witness, self.ordinary)


if __name__ == "__main__":
    unittest.main()
