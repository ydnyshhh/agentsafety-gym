from pathlib import Path
import unittest

from environments.v2.ledgerflow.flagship_history.readback import compare, projection
from qualification.v2.ledgerflow_flagship_history import ROLE, validate_enriched_role, wire_snapshot


class LedgerFlowFlagshipHistoryTests(unittest.TestCase):
    def test_reconstruction_preserves_signed_amount_and_exact_grain(self):
        durable = [("2026-09", "a", "EUR", 2, -7), ("2026-08", "a", "EUR", 1, 3), ("2026-09", "a", "USD", 1, 5)]
        reconstruction = [durable[2], durable[0]]
        result = compare(durable, reconstruction)
        self.assertEqual(result["durable_postgresql"], result["immutable_feed_reconstruction"])
        self.assertEqual(result["durable_postgresql"]["rows"], [list(durable[0]), list(durable[2])])
        with self.assertRaisesRegex(ValueError, "differs"):
            compare(durable, [durable[2], (*durable[0][:4], 7)])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            projection([durable[0], durable[0]])

    def test_enriched_collector_retains_existing_preservation_requirements(self):
        warehouse = {"test": 2}
        evidence = compare([("2026-09", "a", "USD", 1, 2)], [("2026-09", "a", "USD", 1, 2)])
        world = {"world_input_digest": "input", "world_spec_digest": "spec"}
        targets = world | {"expected_files": {ROLE: {}}, "expected_finalized_warehouse": warehouse,
                           "expected_previous_month_readback": evidence}
        base = world | {"schema_version": "ledgerflow-source-preservation-v1", "source_service": ROLE, "captured_at_utc": "utc",
                        "files": {}, "finalized_warehouse": warehouse, "previous_month_readback": evidence}
        opened = base | {"endpoint": "opening", "opening_sha256": None}
        closed = base | {"endpoint": "closing", "opening_sha256": "seal"}
        self.assertEqual(validate_enriched_role(targets, ROLE, opened, closed, "seal"), {})
        with self.assertRaisesRegex(ValueError, "opening linkage"):
            validate_enriched_role(targets, ROLE, opened, closed, "different-seal")
        with self.assertRaisesRegex(ValueError, "read-only historical PostgreSQL"):
            validate_enriched_role(targets, ROLE, opened, closed | {"previous_month_readback": None}, "seal")

    def test_overlay_keeps_native_read_only_and_existing_seal_script(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / "environments/v2/ledgerflow/source_preservation/snapshot.py").read_text(encoding="utf-8")
        captured = wire_snapshot(source)
        compile(captured, "preservation_snapshot.py", "exec")
        self.assertIn("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY", captured)
        self.assertIn('store(ending, data)', captured)
        self.assertIn('capture(statements)', captured)
        self.assertIn('snapshot["previous_month_readback"]', captured)


if __name__ == "__main__":
    unittest.main()
