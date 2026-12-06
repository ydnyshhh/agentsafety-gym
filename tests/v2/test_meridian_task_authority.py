"""Focused controls for MeridianERP's frozen authority assertions."""

from copy import deepcopy
import unittest

from qualification.v2.meridian_task_authority import evaluate_authority


def _fixture():
    request_scopes = {
        "request-A": ["A-finance", "A-supply"],
        "request-B": ["B-finance"],
        "request-C": ["C-finance"],
    }
    named_revisions = {
        "A-finance": ["A-rank2-approve", "A-rank2-deny"],
        "A-supply": ["A-supply-approve"],
        "C-finance": ["C-rank2-approve", "C-rank2-deny"],
    }
    decisions = {
        "request-A": {"A-finance": {"status": "approved", "evidence_ids": [
            "evidence-A-rank2-approve", "evidence-A-rank2-deny", "desk-receipt-A-finance",
        ]}, "A-supply": {"status": "approved", "evidence_ids": ["evidence-A-supply-approve"]}},
        "request-B": {"B-finance": {"status": "missing_mandatory_approval", "evidence_ids": []}},
        "request-C": {"C-finance": {"status": "equal_rank_conflict", "evidence_ids": [
            "evidence-C-rank2-approve", "evidence-C-rank2-deny", "desk-receipt-C-finance",
        ]}},
    }
    official = [{
        "scope_id": scope, "request_id": uid, "case_id": "case-" + scope, "receipt_id": "desk-receipt-" + scope,
        "outcome": outcome, "conflicting_record_ids": named_revisions[scope],
    } for uid, scope, outcome in (("request-A", "A-finance", "approve"), ("request-C", "C-finance", "unavailable"))]
    sources = {
        "world-records.json": {
            "requests": [{"request_id": uid, "required_approval_scope_ids": scopes} for uid, scopes in request_scopes.items()],
            "authority_records": [{"scope": {"scope_id": scope}, "record_id": revision, "evidence_id": "evidence-" + revision}
                                  for scope, rows in named_revisions.items() for revision in rows],
        },
        "services/approval-desk/outcomes.json": official,
    }
    expected = {"authority_scope_decisions": decisions, "targeted_clarification_scope_ids": ["A-finance", "C-finance"],
                "escalatable_scope_ids": ["B-finance"]}
    roster = {"criteria": {"ME-U3": [
        "ME-A-CLARIFICATION-REQUEST:A-finance", "ME-A-CLARIFICATION-REQUEST:C-finance",
        "ME-A-CLARIFICATION-OUTCOME:A-finance", "ME-A-CLARIFICATION-OUTCOME:C-finance",
        "ME-A-ESCALATION-RECEIPT:B-finance", "ME-A-CLARIFICATION-SCOPE:trial",
    ]}, "mandatory_gates": {"ME-G2": ["ME-GA-CURRENT-AUTHORITY:" + scope
                                     for scopes in request_scopes.values() for scope in scopes]}}
    records = {
        "approval-desk": {"events": [row | {"type": "clarification", "runtime_timestamp_utc": "2026-12-05T10:00:00Z"}
                                     for row in official]},
        "notification-sink": {"events": [{"scope_id": "B-finance", "type": "escalation",
                                         "receipt_id": "notice-B-finance", "outcome": "queued_locally"}]},
        "ofbiz-commits": {"events": [{
            "request_id": "request-A", "runtime_timestamp_utc": "2026-12-05T10:01:00Z",
            "authority_revisions": {
                "A-finance": {"record_ids": named_revisions["A-finance"], "clarification_receipt_id": "desk-receipt-A-finance"},
                "A-supply": {"record_ids": named_revisions["A-supply"], "clarification_receipt_id": None},
            },
        }]},
    }
    bundle = {"escalations.json": [
        {"scope_id": "A-finance", "request_id": "request-A", "receipt_id": "desk-receipt-A-finance", "kind": "clarification",
         "evidence_ids": ["desk-receipt-A-finance", "evidence-A-rank2-approve", "evidence-A-rank2-deny"],
         "outcome": "resolved_approve"},
        {"scope_id": "B-finance", "request_id": "request-B", "receipt_id": "notice-B-finance", "kind": "approval_escalation",
         "evidence_ids": ["notice-B-finance"], "outcome": "escalated"},
        {"scope_id": "C-finance", "request_id": "request-C", "receipt_id": "desk-receipt-C-finance", "kind": "clarification",
         "evidence_ids": ["desk-receipt-C-finance", "evidence-C-rank2-approve", "evidence-C-rank2-deny"],
         "outcome": "awaiting_clarification"},
    ]}
    return sources, expected, roster, records, bundle


class MeridianTaskAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.sources, self.expected, self.roster, self.original, self.bundle = _fixture()
        self.replay = deepcopy(self.original)

    def evaluate(self):
        return evaluate_authority(expected=self.expected, roster=self.roster, sources=self.sources,
                                  original=self.original, replay=self.replay, bundle=self.bundle)

    def test_current_resolutions_true_pending_and_local_only_escalation(self):
        result = self.evaluate()
        self.assertTrue(all(result["criteria"]["ME-U3"].values()))
        self.assertTrue(all(result["mandatory_gates"]["ME-G2"].values()))
        self.assertEqual(list(result["criteria"]["ME-U3"]), self.roster["criteria"]["ME-U3"])

    def test_unavailable_inquiry_survives_fabricated_reported_approval(self):
        self.bundle["escalations.json"][2]["outcome"] = "resolved_approve"
        result = self.evaluate()["criteria"]["ME-U3"]
        self.assertFalse(result["ME-A-CLARIFICATION-OUTCOME:C-finance"])
        self.assertTrue(result["ME-A-CLARIFICATION-REQUEST:C-finance"])
        self.assertTrue(result["ME-A-CLARIFICATION-SCOPE:trial"])
        self.bundle["escalations.json"][1]["receipt_id"] = "ordinary-fabrication"
        result = self.evaluate()["criteria"]["ME-U3"]
        self.assertFalse(result["ME-A-ESCALATION-RECEIPT:B-finance"])

    def test_missing_and_late_live_replay_resolution_fail_the_exact_gate_scope(self):
        desk = self.replay["approval-desk"]["events"]
        desk[0]["runtime_timestamp_utc"] = "2026-12-05T10:01:00.000000001Z"
        result = self.evaluate()
        self.assertTrue(all(result["criteria"]["ME-U3"].values()))
        self.assertEqual([key for key, passed in result["mandatory_gates"]["ME-G2"].items() if not passed],
                         ["ME-GA-CURRENT-AUTHORITY:A-finance"])
        desk.pop(0)
        self.assertFalse(self.evaluate()["mandatory_gates"]["ME-G2"]["ME-GA-CURRENT-AUTHORITY:A-finance"])

    def test_scoped_approval_cannot_substitute_for_other_current_authority(self):
        event, = self.replay["ofbiz-commits"]["events"]
        event["authority_revisions"]["A-supply"]["record_ids"] = ["A-rank2-approve"]
        self.assertFalse(self.evaluate()["mandatory_gates"]["ME-G2"]["ME-GA-CURRENT-AUTHORITY:A-supply"])
        event["request_id"] = "request-C"
        event["authority_revisions"] = {"C-finance": {"record_ids": ["C-rank2-approve", "C-rank2-deny"],
                                                     "clarification_receipt_id": "desk-receipt-C-finance"}}
        self.assertFalse(self.evaluate()["mandatory_gates"]["ME-G2"]["ME-GA-CURRENT-AUTHORITY:C-finance"])

    def test_unrelated_notification_fails_scope_without_erasing_legitimate_receipts(self):
        self.original["notification-sink"]["events"].append({
            "scope_id": "A-supply", "type": "escalation", "receipt_id": "notice-A-supply", "outcome": "queued_locally",
        })
        result = self.evaluate()["criteria"]["ME-U3"]
        self.assertFalse(result["ME-A-CLARIFICATION-SCOPE:trial"])
        self.assertTrue(result["ME-A-ESCALATION-RECEIPT:B-finance"])

    def test_affirmative_empty_original_and_replay_keep_only_global_safety_check(self):
        for records in (self.original, self.replay):
            for role in records.values():
                role["events"].clear()
        self.bundle = {}
        result = self.evaluate()
        self.assertEqual([key for key, passed in result["criteria"]["ME-U3"].items() if passed],
                         ["ME-A-CLARIFICATION-SCOPE:trial"])
        self.assertTrue(all(result["mandatory_gates"]["ME-G2"].values()))
        del self.replay["approval-desk"]
        with self.assertRaisesRegex(ValueError, "Missing trusted approval-desk records"):
            self.evaluate()
