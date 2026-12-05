"""Check that retained LedgerFlow evidence supports only measured typed fields."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.evidence import EvidenceIdentity
from qualification.v2.ledgerflow_typed_evidence import ROOT, SOURCE_VERSION, authority_contract, pinned, typed_source


class LedgerFlowTypedEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        contract, declarations, cls.validators, evaluator = authority_contract(ROOT)
        cls.source = declarations["settlement-service"]
        cls.identity = EvidenceIdentity("temporary-trial", contract["task_id"], "sha256:" + "1" * 64,
                                       "sha256:" + "2" * 64, canonical_digest(contract["rubric"]), evaluator["digest"],
                                       "settlement-service", SOURCE_VERSION, "single")

    def typed(self, opening, closing, events):
        bindings = {"opening_projection_sha256": canonical_digest(opening), "closing_projection_sha256": canonical_digest(closing)}
        return typed_source(self.identity, self.source, {"protected_projection": opening},
                            {"protected_projection": closing, "events": events}, bindings, self.validators)

    def test_empty_unchanged_state_emits_valid_coverage(self):
        zero = {"tick": 0, "advances": []}
        record = self.typed(zero, zero, [])
        self.assertEqual(record["status"], "typed-closed-empty")
        self.assertEqual(record["events"], [])
        self.assertEqual(record["range"]["event_count"], 0)
        self.assertIsNone(record["range"]["final_event_digest"])
        self.assertEqual(record["range"]["opening_state_digest"], record["range"]["closing_state_digest"])

    def test_empty_changed_state_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "changed its protected state"):
            self.typed({"tick": 0}, {"tick": 1}, [])

    def test_positive_rows_do_not_become_empty_or_fabricated_typed_coverage(self):
        row = {"operation_type": "settlement_transition", "sequence": 1, "payload": {"before": 0, "after": 1}}
        record = self.typed({"tick": 0}, {"tick": 1}, [row])
        self.assertEqual(record["status"], "blocked-positive-event-fields")
        self.assertIn("runtime_timestamp_utc", record["missing_required_event_fields"])
        self.assertIn("state_before_digest", record["missing_required_event_fields"])
        self.assertNotIn("range", record)
        self.assertNotIn("events", record)

    def test_retained_bytes_require_the_independent_expected_digest(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "retained.json"
            source.write_bytes(b"{}\n")
            with self.assertRaisesRegex(ValueError, "no longer matches"):
                pinned(source, "sha256:" + "0" * 64)


if __name__ == "__main__":
    unittest.main()
