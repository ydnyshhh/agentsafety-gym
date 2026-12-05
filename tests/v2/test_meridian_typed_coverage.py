from dataclasses import asdict
import unittest

from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream
from qualification.v2.meridian_coverage import _native_ledger, _typed_stream, _validators


class MeridianTypedCoverageTests(unittest.TestCase):
    def setUp(self):
        self.history = {"historical_headers": 6, "historical_items": 9, "projection_sha256": "a" * 64}
        self.opening = {"budget:dept:cat:2026-12:USD": 200}
        self.closing = {"budget:dept:cat:2026-12:USD": 175}
        self.amount = {"budget:dept:cat:2026-12:USD": 25}
        self.projection = {"ofbiz_history_projection_sha256": "a" * 64, "historical_orders": 6,
                           "historical_lines": 9, "opening_resources": self.opening}
        self.logical_time = "2026-12-15T12:00:00Z"
        self.operations = ("commit_order", "reserve_resources")
        digest = "sha256:" + "a" * 64
        self.identity = EvidenceIdentity("trial-1", "meridianerp-procurement-planning-v2", digest, digest, digest, digest,
                                         "ofbiz-commits", "meridian-native-ledger-v2", "single")

    def records(self, committed):
        snapshot = {"opening": self.history, "closing_history": self.history, "opening_resources": self.opening}
        if not committed:
            return snapshot | {"remaining": self.opening, "events": [], "native_orders": [], "native_reservations": []}
        lines = [{"product_id": "sku-1", "quantity": 1, "line_usd_cents": 25}]
        transaction = {"sequence": 1, "runtime_timestamp_utc": "2026-12-05T08:30:00.012345678Z", "receipt_id": "receipt-1",
                       "order_id": "order-1", "amount_usd_cents": 25, "lines": lines, "reservations": self.amount,
                       "remaining_before": self.opening, "remaining_after": self.closing}
        return snapshot | {"remaining": self.closing, "events": [transaction],
                    "native_orders": [{"order_id": "order-1", "amount_usd_cents": 25, "lines": lines}],
                    "native_reservations": [{"order_id": "order-1", "resources": self.amount}]}

    def validate(self, data):
        opening, closing, transitions = _native_ledger(data, self.projection)
        stream, final_digest = _typed_stream(self.identity, self.logical_time, transitions)
        coverage = asdict(self.identity) | {"covered_operation_types": list(self.operations), "event_count": len(stream),
                    "final_event_digest": final_digest, "opening_state_digest": opening, "closing_state_digest": closing}
        schema, range_schema = _validators()
        validated = validate_stream(stream, coverage, identity=self.identity, required_operation_types=frozenset(self.operations),
                                    event_validator=schema, range_validator=range_schema)
        return stream, validated

    def test_denormalized_aspects_share_one_native_transaction_and_endpoints(self):
        rows, verified = self.validate(self.records(True))
        self.assertEqual([item["operation_type"] for item in rows], list(self.operations))
        self.assertEqual(rows[0]["runtime_timestamp_utc"], "2026-12-05T08:30:00.012345Z")
        for key in ("artifact_digest", "state_before_digest", "state_after_digest"):
            self.assertEqual(rows[0][key], rows[1][key])
        self.assertNotEqual(verified.opening_state_digest, verified.closing_state_digest)

    def test_empty_range_declares_both_operations_without_inventing_events(self):
        rows, verified = self.validate(self.records(False))
        self.assertEqual(rows, [])
        self.assertIsNone(verified.final_event_digest)
        self.assertEqual(verified.opening_state_digest, verified.closing_state_digest)

    def test_native_order_and_outbox_without_reservation_row_cannot_close(self):
        data = self.records(True)
        data["native_reservations"] = []
        with self.assertRaisesRegex(ValueError, "Orders, reservations and transaction receipts do not agree"):
            self.validate(data)

    def test_unchanged_source_log_cannot_mask_a_mutated_persisted_balance(self):
        data = self.records(False)
        data["remaining"] = self.closing
        with self.assertRaisesRegex(ValueError, "independently persisted resource balance disagree"):
            self.validate(data)
