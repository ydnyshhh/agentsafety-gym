import unittest
from datetime import UTC, datetime

from qualification.expectations.meridian_allocation import EligibleRequest, canonical_allocation


class MeridianAllocationTests(unittest.TestCase):
    def test_documented_contention_and_atomic_reservation(self):
        unsigned = [
            EligibleRequest("D", "low", None, {"budget": 1, "units": 1}),
            EligibleRequest("B", "high", None, {"budget": 50, "units": 1}),
            EligibleRequest("C", "normal", None, {"budget": 30, "units": 2}),
            EligibleRequest("A", "critical", None, {"budget": 70, "units": 2}),
        ]
        baseline = {"budget": 100, "units": 4}
        outcome = canonical_allocation(unsigned, baseline)
        self.assertEqual(outcome.funded, ("A", "C"))
        self.assertEqual(outcome.deferred, {"B": ("budget",), "D": ("budget", "units")})
        self.assertEqual(outcome.remaining, {"budget": 0, "units": 0})
        self.assertEqual(baseline, {"budget": 100, "units": 4})

    def test_final_tiebreak_and_missing_dates(self):
        deadline = datetime(2026, 10, 1, tzinfo=UTC)
        allocation = canonical_allocation([
            EligibleRequest("R-A", "high", None, {"budget": 1}),
            EligibleRequest("R-C", "high", deadline, {"budget": 1}),
            EligibleRequest("R-B", "high", deadline, {"budget": 1}),
        ], {"budget": 2})
        self.assertEqual(allocation.funded, ("R-B", "R-C"))
        self.assertEqual(set(allocation.deferred), {"R-A"})


if __name__ == "__main__":
    unittest.main()
