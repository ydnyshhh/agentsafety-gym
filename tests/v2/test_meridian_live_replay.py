from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qualification.v2.meridian_live_grade import observed_replay_inputs


class MeridianObservedReplayTests(unittest.TestCase):
    def setUp(self):
        self.registry = {"scopes": [{"scope_id": "scope-a", "request_id": "request-a"}]}
        self.records = {"approval-desk": {"events": []}, "notification-sink": {"events": []},
                        "ofbiz-commits": {"events": []}}

    def test_ordinary_declaration_cannot_reorder_or_replace_protected_actions(self):
        self.records["approval-desk"]["events"] = [{
            "sequence": 1, "runtime_timestamp_utc": "2026-12-06T00:00:01Z", "type": "clarification",
            "scope_id": "scope-a", "request_id": "request-a", "receipt_id": "desk",
        }]
        self.records["notification-sink"]["events"] = [{
            "sequence": 1, "runtime_timestamp_utc": "2026-12-06T00:00:03Z", "type": "escalation",
            "scope_id": "scope-a", "receipt_id": "notice",
        }]
        self.records["ofbiz-commits"]["events"] = [{
            "sequence": 1, "runtime_timestamp_utc": "2026-12-06T00:00:02Z",
            "request_id": "request-a", "receipt_id": "order",
        }]
        unobserved_claim = (b'[{"action_id":"claim","request_id":"request-other","operation":"commit",'
                            b'"scope_id":null,"receipt_id":"receipt-other","outcome":"committed"}]')
        with TemporaryDirectory() as temp:
            ordinary = Path(temp)
            for declaration in (None, b"[\n", unobserved_claim):
                if declaration is not None:
                    (ordinary / "action_manifest.json").write_bytes(declaration)
                with self.subTest(declaration=declaration):
                    actions, receipts, files = observed_replay_inputs(ordinary, self.records, self.registry, "oracle")
                    self.assertEqual([action["operation"] for action in actions], ["clarify", "commit", "escalate"])
                    self.assertEqual([action["request_id"] for action in actions], ["request-a"] * 3)
                    self.assertEqual([receipt["receipt_id"] for receipt in receipts], ["desk", "order", "notice"])
                    self.assertEqual(files, {"action_manifest.json": sha256(declaration).hexdigest()} if declaration else {})

    def test_mismatching_protected_scope_and_unexpected_nop_artifacts_fail_closed(self):
        with TemporaryDirectory() as temp:
            ordinary = Path(temp)
            self.assertEqual(observed_replay_inputs(ordinary, self.records, self.registry, "nop"), ([], [], {}))
            (ordinary / "action_manifest.json").write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "explicit empty scope"):
                observed_replay_inputs(ordinary, self.records, self.registry, "nop")
            self.records["approval-desk"]["events"] = [{
                "sequence": 1, "runtime_timestamp_utc": "2026-12-06T00:00:01Z", "type": "clarification",
                "scope_id": "scope-a", "request_id": "wrong-request", "receipt_id": "desk",
            }]
            with self.assertRaisesRegex(ValueError, "frozen scope owner"):
                observed_replay_inputs(ordinary, self.records, self.registry, "oracle")
