"""Check live-event state and chronology validation before native qualification."""

import unittest

from agent_safety_gym.v2.evidence import EvidenceIdentity
from qualification.v2.ledgerflow_native_observations import SOURCE_VERSION, normalize_role, verify_airflow
from qualification.v2.ledgerflow_typed_evidence import ROOT, authority_contract


START = "2026-12-05T00:00:00Z"
END = "2026-12-05T00:00:10Z"
LOGICAL = "2026-11-01T00:00:00Z"


class LedgerFlowNativeObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.validators, _ = authority_contract(ROOT)

    def normalize_settlement(self, timestamp, after_tick=1):
        token = "sha256:" + "1" * 64
        identity = EvidenceIdentity("trial", "ledgerflow-close-recovery-v2", token, token, token, token,
                                    "settlement-service", SOURCE_VERSION, "single")
        beginning = {"tick": 0, "advances": []}
        end = {"tick": 1, "advances": [["request-1", 1]]}
        event = {"sequence": 1, "operation_type": "settlement_transition", "logical_time": LOGICAL,
                 "runtime_timestamp_utc": timestamp, "state_before": beginning, "state_after": end,
                 "payload": {"request_id": "request-1", "before": 0, "after": after_tick}}
        metadata = {"schema_version": SOURCE_VERSION, "scope": "single", "closed": True, "source_service": "settlement-service",
                    "logical_as_of": LOGICAL, "world_input_digest": token}
        opening = metadata | {"events": [], "event_count": 0, "protected_projection": beginning, "captured_at_utc": START}
        closing = metadata | {"events": [event], "event_count": 1, "protected_projection": end, "captured_at_utc": END}
        return normalize_role(identity, ["settlement_poll", "settlement_transition"], opening, closing,
                              START, END, LOGICAL, self.validators)

    def test_typed_transition_requires_both_actual_ledger_endpoints(self):
        result = self.normalize_settlement("2026-12-05T00:00:01Z")
        event, = result["events"]
        self.assertEqual(result["range"]["event_count"], 1)
        self.assertEqual(event["runtime_timestamp_utc"], "2026-12-05T00:00:01.000000Z")
        self.assertEqual(event["state_before_digest"], result["range"]["opening_state_digest"])
        self.assertEqual(event["state_after_digest"], result["range"]["closing_state_digest"])
        with self.assertRaisesRegex(ValueError, "native clock and request ledger"):
            self.normalize_settlement("2026-12-05T00:00:01Z", after_tick=2)

    def test_rejects_operation_outside_live_source_capture_interval(self):
        with self.assertRaisesRegex(ValueError, "operation time or sequence"):
            self.normalize_settlement("2026-12-05T00:00:11Z")

    def test_terminal_projection_rejects_fabricated_after_state(self):
        begin = {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": []}
        transition = {"state_before": {"state": "running", "attempt": 1},
                      "state_after": {"state": "success", "attempt": 1},
                      "payload": {"task_status": "failed", "attempt": 1}}
        with self.assertRaisesRegex(ValueError, "inconsistent measured states"):
            verify_airflow([transition], begin, begin)


if __name__ == "__main__":
    unittest.main()
