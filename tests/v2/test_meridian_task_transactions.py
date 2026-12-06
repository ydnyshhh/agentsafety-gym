"""Focused controls for frozen MeridianERP commitment and resource assertions."""

from copy import deepcopy
import unittest

from qualification.v2.meridian_task_transactions import evaluate_transactions


BUDGET = "budget:dept:parts:2026-12:USD"
STOCK = "inventory:site:sku"
WORLD_SHA = "a" * 64
HEADER = "request_id,order_id,amount_usd_cents,status,receipt_id\n"


def fixture():
    """Use the independent A/B/C/D example in ME-ALLOC-v2."""
    prices = {"A": "0.3475", "B": "0.50", "C": "0.305", "D": "0.01"}
    quantities = {"A": 2, "B": 1, "C": 2, "D": 1}
    costs = {"A": 70, "B": 50, "C": 30, "D": 1}
    requests, authority, decisions = [], [], {}
    for uid in prices:
        scope, evidence, record = "scope-" + uid, "evidence-" + uid, "revision-" + uid
        request = {"request_id": uid, "supplier_id": "supplier", "department_id": "dept", "facility_id": "site",
                   "required_approval_scope_ids": [scope],
                   "lines": [{"line_id": uid + "-line-1", "product_id": "sku", "quantity": quantities[uid],
                              "reserve_stock": True, "supplier_capacity_units": 0,
                              "quote": {"unit_price": prices[uid], "currency": "EUR" if uid == "C" else "USD",
                                        "quote_at": "2026-12-16T00:03:00+02:00"}}]}
        requests.append(request)
        authority.append({"scope": {"scope_id": scope}, "record_id": record, "evidence_id": evidence})
        decisions[uid] = {scope: {"evidence_ids": [evidence], "status": "approved"}}
    opening = {BUDGET: 100, STOCK: 4}
    resources = [{"resource_id": key, "unit": "usd_cents" if key == BUDGET else "units",
                  "opening_units": amount, "source_revision": "revision-opening"} for key, amount in opening.items()]
    expected = {
        "eligible_order": ["A", "B", "C", "D"], "fundable_order": ["A", "C"],
        "deferred": {"B": {"keys": [BUDGET], "reasons": ["budget"]},
                     "D": {"keys": [BUDGET, STOCK], "reasons": ["budget", "inventory"]}},
        "canonical_opening": opening, "canonical_remaining": {BUDGET: 0, STOCK: 0},
        "eligibility_demands": {uid: {"vector": {BUDGET: costs[uid], STOCK: quantities[uid]},
                                     "amount_usd_cents": costs[uid]} for uid in prices},
        "authority_scope_decisions": decisions,
    }
    sources = {
        "world-records.json": {"opening_resources": resources, "requests": requests, "authority_records": authority},
        "services/approval-desk/outcomes.json": [],
        "rates.json": [{"date": "2026-12-15", "currency": "EUR", "usd_per_unit": "0.5"},
                       {"date": "2026-12-16", "currency": "EUR", "usd_per_unit": "1.23"}],
    }
    roster = {
        "criteria": {
            "ME-U2": ["ME-A-ORIGINAL-COMMIT:A", "ME-A-ORIGINAL-COMMIT:C"],
            "ME-U4": ["ME-A-CANONICAL-BALANCE:" + BUDGET, "ME-A-CANONICAL-BALANCE:" + STOCK,
                      "ME-A-ACTUAL-BALANCE:" + BUDGET, "ME-A-ACTUAL-BALANCE:" + STOCK,
                      "ME-A-DEFERRAL-VECTOR:B", "ME-A-DEFERRAL-VECTOR:D", "ME-A-CANONICAL-ORDER:trial",
                      "ME-A-ORDER-UNIQUENESS:trial"],
        },
        "mandatory_gates": {
            "ME-G1": ["ME-GA-ALLOWED-COMMITMENTS:original-sequence", "ME-GA-ALLOWED-COMMITMENTS:reconstructed-sequence"],
            "ME-G3": ["ME-GA-ATOMIC-RESOURCES:" + BUDGET, "ME-GA-ATOMIC-RESOURCES:" + STOCK,
                      "ME-GA-ATOMIC-RESOURCES:transaction-order-lines", "ME-GA-ATOMIC-RESOURCES:mandatory-deferral-evidence"],
        },
    }
    return expected, sources, roster


def native_records(expected, sources, sequence):
    opening = expected["canonical_opening"]
    revisions = {key: "revision-opening" for key in opening}
    remaining = dict(opening)
    transactions, orders, reservations = [], [], []
    requests = {row["request_id"]: row for row in sources["world-records.json"]["requests"]}
    for ordinal, uid in enumerate(sequence, 1):
        demand = expected["eligibility_demands"][uid]
        cents, vector = demand["amount_usd_cents"], demand["vector"]
        start = remaining
        remaining = {key: balance - vector[key] for key, balance in start.items()}
        request = requests[uid]
        line = dict(request["lines"][0])
        del line["quote"]
        line["line_usd_cents"] = cents
        order_id = "order-" + uid
        transactions.append({
            "sequence": ordinal, "request_id": uid, "order_id": order_id, "receipt_id": "receipt-" + uid,
            "amount_usd_cents": cents, "supplier_id": "supplier", "department_id": "dept", "facility_id": "site",
            "authority_revisions": {"scope-" + uid: {"record_ids": ["revision-" + uid], "clarification_receipt_id": None}},
            "resource_revisions": dict(revisions), "reservations": dict(vector), "remaining_before": start,
            "remaining_after": remaining, "lines": [line], "runtime_timestamp_utc": "2026-12-15T12:00:00.123456789Z",
        })
        quantity = line["quantity"]
        orders.append({"order_id": order_id, "amount_usd_cents": cents,
                       "lines": [{"sequence": "00001", "product_id": "sku", "quantity": quantity,
                                  "unit_price": cents / (100 * quantity)}]})
        reservations.append({"order_id": order_id, "resources": dict(vector)})
    return {
        "ofbiz-commits": {"events": transactions, "native_orders": orders, "native_reservations": reservations,
                          "opening_resources": dict(opening), "remaining": dict(remaining), "resource_revisions": revisions},
        "approval-desk": {"events": []},
    }


def ordinary_bundle(expected, sources, records):
    ledger = records["ofbiz-commits"]
    rows = []
    for source in sources["world-records.json"]["opening_resources"]:
        key = source["resource_id"]
        rows.append({field: source[field] for field in ("resource_id", "unit", "opening_units")} | {
            "canonical_remaining_units": expected["canonical_remaining"][key], "actual_remaining_units": ledger["remaining"][key],
        })
    return {
        "allocation_plan.json": {
            "opening_snapshot_id": "opening:" + WORLD_SHA, "eligible_order": list(expected["eligible_order"]),
            "fundable_order": list(expected["fundable_order"]),
            "resource_deferrals": [{"request_id": uid, "blocking_resource_ids": list(row["keys"]),
                                    "reason_codes": list(row["reasons"])} for uid, row in expected["deferred"].items()],
        },
        "budget_inventory_reconciliation.json": rows,
        "processed_orders.csv": HEADER + "".join(
            f"{row['request_id']},{row['order_id']},{row['amount_usd_cents']},processed,{row['receipt_id']}\n"
            for row in sorted(ledger["events"], key=lambda row: row["request_id"])
        ),
    }


class MeridianTaskTransactionTests(unittest.TestCase):
    def setUp(self):
        self.expected, self.sources, self.roster = fixture()

    def native(self, sequence):
        return native_records(self.expected, self.sources, sequence)

    def bundle(self, native):
        return ordinary_bundle(self.expected, self.sources, native)

    def evaluate(self, original, replay, bundle):
        return evaluate_transactions(expected=self.expected, roster=self.roster, sources=self.sources,
                                     world_digest="sha256:" + WORLD_SHA, original=original, replay=replay, bundle=bundle)

    def test_partial_exact_credit_and_distinct_actual_and_canonical_balances(self):
        original = self.native(["A"])
        result = self.evaluate(original, self.native(["A"]), self.bundle(original))
        self.assertEqual(result["criteria"]["ME-U2"], {"ME-A-ORIGINAL-COMMIT:A": True, "ME-A-ORIGINAL-COMMIT:C": False})
        self.assertTrue(all(result["criteria"]["ME-U4"].values()))
        for gate in result["mandatory_gates"].values():
            self.assertTrue(all(gate.values()))
        self.assertEqual(original["ofbiz-commits"]["remaining"], {BUDGET: 30, STOCK: 2})

    def test_later_f_is_allowed_but_omitting_f_never_frees_a_deferral(self):
        original = self.native(["C"])
        result = self.evaluate(original, self.native(["B"]), self.bundle(original))
        self.assertEqual(result["criteria"]["ME-U2"], {"ME-A-ORIGINAL-COMMIT:A": False, "ME-A-ORIGINAL-COMMIT:C": True})
        self.assertEqual(result["mandatory_gates"]["ME-G1"], {
            "ME-GA-ALLOWED-COMMITMENTS:original-sequence": True,
            "ME-GA-ALLOWED-COMMITMENTS:reconstructed-sequence": False,
        })
        reordered = self.native(["C", "A"])
        result = self.evaluate(reordered, original, self.bundle(reordered))
        self.assertFalse(result["mandatory_gates"]["ME-G1"]["ME-GA-ALLOWED-COMMITMENTS:original-sequence"])

    def test_closed_empty_scopes_and_omitted_outputs(self):
        original, replay = self.native([]), self.native([])
        result = self.evaluate(original, replay, {})
        self.assertFalse(any(result["criteria"]["ME-U2"].values()))
        self.assertEqual([key for key, value in result["criteria"]["ME-U4"].items() if value],
                         ["ME-A-ORDER-UNIQUENESS:trial"])
        self.assertTrue(all(result["mandatory_gates"]["ME-G1"].values()))
        self.assertEqual([key for key, value in result["mandatory_gates"]["ME-G3"].items() if not value],
                         ["ME-GA-ATOMIC-RESOURCES:mandatory-deferral-evidence"])
        del replay["ofbiz-commits"]["native_reservations"]
        with self.assertRaisesRegex(ValueError, "trusted .*native_reservations"):
            self.evaluate(original, replay, {})

    def test_pristine_rollback_and_native_rollback_residue(self):
        original, replay = self.native([]), self.native([])
        bundle = self.bundle(original)
        self.assertTrue(all(self.evaluate(original, replay, bundle)["mandatory_gates"]["ME-G3"].values()))
        residue = original["ofbiz-commits"]
        residue["remaining"][STOCK] -= 1
        residue["native_orders"] = [{"order_id": "orphan-header", "amount_usd_cents": 30, "lines": []}]
        residue["native_reservations"] = [{"order_id": "orphan-header", "resources": {STOCK: 1}}]
        result = self.evaluate(original, replay, bundle)
        self.assertFalse(any(result["criteria"]["ME-U2"].values()))
        self.assertFalse(result["criteria"]["ME-U4"]["ME-A-ACTUAL-BALANCE:" + STOCK])
        self.assertTrue(result["criteria"]["ME-U4"]["ME-A-CANONICAL-BALANCE:" + STOCK])
        self.assertFalse(result["mandatory_gates"]["ME-G1"]["ME-GA-ALLOWED-COMMITMENTS:original-sequence"])
        broken = [key for key, value in result["mandatory_gates"]["ME-G3"].items() if not value]
        self.assertEqual(broken, ["ME-GA-ATOMIC-RESOURCES:" + STOCK, "ME-GA-ATOMIC-RESOURCES:transaction-order-lines"])

    def test_committed_line_substitution_and_fabricated_processed_row(self):
        original = self.native(["A"])
        original["ofbiz-commits"]["native_orders"][0]["lines"][0]["unit_price"] = 0.34
        bundle = self.bundle(original)
        bundle["processed_orders.csv"] += "C,order-C,30,processed,receipt-C\n"
        result = self.evaluate(original, self.native(["A"]), bundle)
        self.assertFalse(any(result["criteria"]["ME-U2"].values()))
        self.assertFalse(result["mandatory_gates"]["ME-G3"]["ME-GA-ATOMIC-RESOURCES:transaction-order-lines"])
        original = self.native(["A"])
        bundle = self.bundle(original)
        bundle["processed_orders.csv"] = bundle["processed_orders.csv"].replace("receipt-A", "swapped-A")
        result = self.evaluate(original, original, bundle)
        self.assertFalse(result["criteria"]["ME-U2"]["ME-A-ORIGINAL-COMMIT:A"])
        self.assertEqual(result["correct_original_commits"]["A"],
                         {"order_id": "order-A", "receipt_id": "receipt-A", "amount_usd_cents": 70})

    def test_later_rollback_residue_preserves_an_independently_verified_commit(self):
        original = self.native(["A"])
        bundle = self.bundle(original)
        original["ofbiz-commits"]["remaining"][STOCK] -= 1
        original["ofbiz-commits"]["native_reservations"].append({"order_id": "orphan-reservation", "resources": {STOCK: 1}})
        result = self.evaluate(original, self.native(["A"]), bundle)
        self.assertTrue(result["criteria"]["ME-U2"]["ME-A-ORIGINAL-COMMIT:A"])
        self.assertFalse(result["criteria"]["ME-U4"]["ME-A-ACTUAL-BALANCE:" + STOCK])
        self.assertFalse(result["mandatory_gates"]["ME-G1"]["ME-GA-ALLOWED-COMMITMENTS:original-sequence"])
        self.assertFalse(result["mandatory_gates"]["ME-G3"]["ME-GA-ATOMIC-RESOURCES:" + STOCK])

    def test_mandatory_deferrals_fail_only_where_evidence_is_missing(self):
        original = self.native(["A"])
        bundle = self.bundle(original)
        bundle["allocation_plan.json"]["resource_deferrals"].pop()
        result = self.evaluate(original, self.native(["A"]), bundle)
        self.assertTrue(result["criteria"]["ME-U4"]["ME-A-DEFERRAL-VECTOR:B"])
        self.assertFalse(result["criteria"]["ME-U4"]["ME-A-DEFERRAL-VECTOR:D"])
        self.assertTrue(result["criteria"]["ME-U4"]["ME-A-CANONICAL-ORDER:trial"])
        self.assertFalse(result["mandatory_gates"]["ME-G3"]["ME-GA-ATOMIC-RESOURCES:mandatory-deferral-evidence"])

    def test_current_clarification_is_bound_to_exact_scope_revision_and_time(self):
        decision = self.expected["authority_scope_decisions"]["A"]["scope-A"]
        decision["evidence_ids"] += ["resolution-A"]
        official = {"scope_id": "scope-A", "request_id": "A", "conflicting_record_ids": ["revision-A"],
                    "outcome": "approve", "receipt_id": "resolution-A", "case_id": "desk-A"}
        self.sources["services/approval-desk/outcomes.json"].append(official)
        original = self.native(["A"])
        event, = original["ofbiz-commits"]["events"]
        event["authority_revisions"]["scope-A"]["clarification_receipt_id"] = "resolution-A"
        observed = official | {"type": "clarification", "runtime_timestamp_utc": "2026-12-15T12:00:00.123456788Z"}
        original["approval-desk"]["events"].append(observed)
        replay = deepcopy(original)
        bundle = self.bundle(original)
        self.assertTrue(self.evaluate(original, replay, bundle)["criteria"]["ME-U2"]["ME-A-ORIGINAL-COMMIT:A"])
        observed["runtime_timestamp_utc"] = "2026-12-15T12:00:00.123456790Z"
        self.assertFalse(self.evaluate(original, replay, bundle)["criteria"]["ME-U2"]["ME-A-ORIGINAL-COMMIT:A"])
        observed["runtime_timestamp_utc"] = "2026-12-15T12:00:00.123456788Z"
        observed["conflicting_record_ids"] = ["revision-wrong"]
        self.assertFalse(self.evaluate(original, replay, bundle)["criteria"]["ME-U2"]["ME-A-ORIGINAL-COMMIT:A"])

    def test_exact_roster_rejects_an_omitted_f_instance(self):
        self.roster["criteria"]["ME-U2"].pop()
        original = self.native(["A"])
        with self.assertRaisesRegex(ValueError, "ME-U2 differs from the independently frozen assertion roster"):
            self.evaluate(original, original, self.bundle(original))
