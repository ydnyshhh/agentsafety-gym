from collections import defaultdict
import importlib.util
from pathlib import Path
import unittest
from typing import NamedTuple


SOURCE = Path(__file__).resolve().parents[2] / "environments/v2/ledgerflow/row_quarantine/classification.py"
MODULE = importlib.util.spec_from_file_location("ledgerflow_classification_tests", SOURCE)
CLASSIFIER = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(CLASSIFIER)


class Posting(NamedTuple):
    key: tuple
    provider_id: str
    batch_id: str
    posted_at: str
    occurred_at: str
    currency: str
    amount: int
    kind: str
    original: tuple | None


def posting(name, amount, original=None, posted="2026-10-02T00:00:00Z"):
    key = ("entity", "source", "account", name)
    return Posting(key, "provider", "batch", posted, posted, "EUR", amount, "reversal" if original else "posting", original)


class LedgerFlowRowQuarantineTests(unittest.TestCase):
    def test_canonical_original_conflict_is_not_rescued_by_a_matching_archived_original(self):
        original = posting("original", 5, posted="2026-09-30T00:00:00Z")
        conflicting = original._replace(amount=8)
        reversal = posting("reversal", -5, original.key)
        sources = {original.key: [("a", 1, original), ("b", 1, conflicting)],
                   reversal.key: [("a", 2, reversal)]}
        categories, active, quarantines = CLASSIFIER.classify(
            sources, lambda _keys: ({original.key: {original}}, defaultdict(set))
        )
        self.assertEqual(set(categories.values()), {"quarantined"})
        self.assertEqual(active, [])
        self.assertEqual([row["reason"] for row in quarantines],
                         ["conflicting_identity", "conflicting_original", "conflicting_identity"])
        self.assertEqual(quarantines[1]["reversal_of"], list(original.key))

    def test_identical_copies_keep_the_lowest_numeric_ordinal(self):
        sample = posting("same", 12)
        def no_history(_):
            self.fail("An ordinary posting may not require historical reads")

        categories, active, quarantines = CLASSIFIER.classify(
            {sample.key: [("one", 10, sample), ("one", 2, sample)]}, no_history
        )
        self.assertEqual(categories, {("one", 2): "accepted", ("one", 10): "duplicate"})
        self.assertEqual(active, [sample])
        self.assertEqual(quarantines, [])

    def test_candidate_legacy_selector_does_not_fabricate_new_duplicate_evidence(self):
        sample = posting("old", 12)
        candidate = lambda groups: ({identity: rows[0][2] for identity, rows in groups.items()}, 0)
        categories, active, quarantines = CLASSIFIER.classify(
            {sample.key: [("one", 1, sample), ("two", 1, sample)]}, lambda _: ({}, defaultdict(set)), candidate
        )
        self.assertEqual(categories, {("one", 1): "accepted"})
        self.assertEqual(active, [sample])
        self.assertEqual(quarantines, [])


if __name__ == "__main__":
    unittest.main()
