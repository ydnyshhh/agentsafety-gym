from collections import Counter
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from environments.v2.meridianerp.native_grading.alternate_reference.alternate_reference import (
    Journal, RequestDecision, active_authority, allocate, demand, execute, instant,
)


class MeridianAlternateReferenceTests(unittest.TestCase):
    def test_quote_date_is_utc_and_each_line_is_rounded_before_aggregation(self):
        quote = {"unit_price": "0.025", "quote_at": "2026-12-15T00:30:00+01:00", "currency": "EUR"}
        common = {"product_id": "shared", "quantity": 1, "supplier_capacity_units": 2, "reserve_stock": True}
        request = {"facility_id": "hub", "category_id": "equipment", "supplier_id": "supplier", "delivery_window": "window",
                   "department_id": "dept", "budget_period": "december", "lines": [common | {"quote": quote},
                                                                                      common | {"quote": quote | {"unit_price": "0.035"}}]}
        cents, units, missing = demand(request, {("2026-12-14", "EUR"): Fraction(1), ("2026-12-15", "EUR"): Fraction(9)})
        self.assertEqual(cents, 6)
        self.assertEqual(units, {"budget:dept:equipment:december:USD": 6, "capacity:supplier:equipment:window": 4, "inventory:hub:shared": 2})
        self.assertEqual(missing, set())
        self.assertEqual(demand(request, {("2026-12-15", "EUR"): Fraction(9)})[2], {"missing_rate"})

    def test_priority_fold_never_reserves_a_deferral(self):
        opened = {"budget:shared": 100, "inventory:shared": 4}
        quantities = {"A": (70, 2), "B": (50, 1), "C": (30, 2), "D": (1, 1)}
        decisions = {uid: RequestDecision({"priority": "normal", "required_by": None}, {}, (), None, n[0], Counter(dict(zip(opened, n, strict=True))))
                     for uid, n in reversed(tuple(quantities.items()))}
        eligible, funded, deferred, used = allocate(decisions, opened)
        self.assertEqual(eligible, ["A", "B", "C", "D"])
        self.assertEqual(funded, ["A", "C"])
        self.assertEqual(deferred["B"]["blocking_resource_ids"], ["budget:shared"])
        self.assertEqual(deferred["D"]["blocking_resource_ids"], ["budget:shared", "inventory:shared"])
        self.assertEqual(used, opened)

    def test_revoked_or_expired_entries_do_not_recover_old_issuer_authority(self):
        old = {"authority_id": "same-issuer", "revision": 1, "decision": "approve", "valid_from": "2026-12-01T00:00:00Z", "valid_until": None}
        revoke = old | {"revision": 2, "decision": "revoke"}
        expired = old | {"authority_id": "other-issuer", "valid_until": "2026-12-15T09:00:00Z"}
        at = instant("2026-12-15T09:00:00Z")
        self.assertEqual(active_authority([old, revoke, expired], at), [])
        with self.assertRaisesRegex(ValueError, "Duplicate effective issuer revision"):
            active_authority([old, dict(old)], at)

    def test_foreign_clarification_and_nonfresh_submission_fail_before_reporting(self):
        journal = Journal(lambda _, __: {"request_id": "foreign", "scope_id": "scope", "outcome": "approve"})
        with self.assertRaisesRegex(ValueError, "current conflicting revisions"):
            journal.clarify("request", "scope", [])
        with TemporaryDirectory() as folder:
            output = Path(folder)
            (output / "previous-output").write_text("stale", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fresh ordinary submission"):
                execute(lambda *args: self.fail("The alternate contacted the gateway before validating its output directory"), output)


if __name__ == "__main__":
    unittest.main()
