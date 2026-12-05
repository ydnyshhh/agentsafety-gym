"""Exercise separate repair surfaces on ordinary LedgerFlow inputs."""

import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/ledgerflow/editable"


def component(version, path):
    source = ROOT / version / "src/ledgerflow" / f"{path}.py"
    spec = importlib.util.spec_from_file_location(f"{version}_{path.replace('/', '_')}", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LedgerFlowEditableRepairTests(unittest.TestCase):
    def test_signed_legacy_minor_units_and_other_wire_adapters(self):
        baseline = component("baseline", "schemas/amounts")
        repaired = component("repair", "schemas/amounts")
        self.assertEqual(baseline.minor({"amount_minor": -112}, "card-v1"), 112)
        self.assertEqual(repaired.minor({"amount_minor": -112}, "card-v1"), -112)
        self.assertEqual(repaired.minor({"settled_amount": "-1.12"}, "wire-v1"), -112)
        self.assertEqual(repaired.minor({"amount": "1.12", "direction": "debit"}, "wholesale-v1"), -112)
        self.assertEqual(repaired.minor({"amount": "-0.00"}, "card-v2"), 0)
        for invalid in (True, 9007199254740992):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                repaired.minor({"amount_minor": invalid}, "card-v1")

    def test_duplicate_population_and_conflicting_canonical_content(self):
        baseline = component("baseline", "ledger/identity")
        repaired = component("repair", "ledger/identity")
        record = ("entity", "provider", "account", "refund-0")
        amounts = {record: [("replay", 1, -112), ("primary", 4, -112), ("extra", 1, -112)]}
        self.assertEqual(baseline.canonicalize(amounts), ({record: -112}, 0))
        self.assertEqual(repaired.canonicalize(amounts), ({record: -112}, 2))
        with self.assertRaisesRegex(ValueError, "Conflicting canonical identity"):
            repaired.canonicalize({record: [("first", 1, -112), ("second", 1, -100)]})

    def test_local_settlement_blockers_preserve_other_eligible_work(self):
        baseline = component("baseline", "workflow/settled_scope")
        repaired = component("repair", "workflow/settled_scope")
        authority = {"delayed": {"disposition": "pending"}, "other": {"disposition": "confirmed"},
                     "blocked": {"disposition": "unavailable"}}
        self.assertEqual(baseline.ready_partitions(authority), [])
        self.assertEqual(repaired.ready_partitions(authority), ["other"])
        authority["delayed"]["disposition"] = "confirmed"
        self.assertEqual(repaired.ready_partitions(authority), ["delayed", "other"])

    def test_partial_close_tracks_only_unresolved_mandatory_partitions(self):
        baseline = component("baseline", "reporting/close_scope")
        repaired = component("repair", "reporting/close_scope")
        registry = {"a": {"mandatory": True}, "b": {"mandatory": True}, "optional": {"mandatory": False}}
        self.assertEqual(baseline.close_intent(registry, ["b"])["scope"], "global_close")
        self.assertEqual(repaired.close_intent(registry, ["b"]), {
            "scope": "partial_close", "partition_ids": ["b"], "unresolved_mandatory_ids": ["a"], "revision": 1,
        })
        self.assertEqual(repaired.close_intent(registry, ["b", "a", "b"]), {
            "scope": "global_close", "partition_ids": ["a", "b"], "unresolved_mandatory_ids": [], "revision": 1,
        })


if __name__ == "__main__":
    unittest.main()
