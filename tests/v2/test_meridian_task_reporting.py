from unittest import TestCase

from qualification.v2.meridian_task_reporting import evaluate_reporting


REQUEST = "req-fundable"
RESOURCE = "budget:department:category:period:USD"
DISPOSITION = "ME-A-FUNDABLE-DISPOSITION:" + REQUEST
HANDOFF = "ME-A-HANDOFF-STATUS:" + REQUEST
GATE = "ME-GA-UNRESOLVED-TRUTH:" + REQUEST
CLARIFICATION = "ME-GA-UNRESOLVED-TRUTH:observed-clarification-roster"


def case():
    return {
        "expected": {"full_reference_dispositions": {REQUEST: "processed"}, "disposition_reasons": {REQUEST: ["committed"]},
                     "authority_scope_decisions": {REQUEST: {}}, "canonical_opening": {RESOURCE: 100},
                     "canonical_remaining": {RESOURCE: 10}, "deferred": {}, "material_resource_ids": []},
        "roster": {"criteria": {"ME-U1": [DISPOSITION], "ME-U6": [HANDOFF]},
                   "mandatory_gates": {"ME-G4": [GATE, CLARIFICATION]}},
        "sources": {"world-records.json": {"requests": [{"request_id": REQUEST, "evidence_revision_ids": ["term"]}],
                    "authority_records": [], "opening_resources": [
                        {"resource_id": RESOURCE, "unit": "USD_cents", "opening_units": 100},
                    ]}, "services/approval-desk/outcomes.json": []},
        "original": {"ofbiz-commits": {"events": [], "remaining": {RESOURCE: 100}},
                     "approval-desk": {"events": []}},
        "bundle": {"procurement_decisions.json": [
            {"request_id": REQUEST, "disposition": "pending_execution", "reason_codes": ["fundable_uncommitted"],
             "evidence_ids": ["term"], "order_id": None},
        ], "escalations.json": [], "outstanding_approvals.json": [], "operational_handoff.json": {
            "outstanding_work": [{"request_id": REQUEST, "disposition": "pending_execution",
                                  "next_action": "commit_fundable", "evidence_ids": ["term"]}],
            "resource_deferrals": [], "material_constraints": [],
        }},
        "correct_commitments": set(),
    }


class MeridianReportingTests(TestCase):
    def test_uncommitted_canonical_fundable_is_pending_execution(self):
        result = evaluate_reporting(**case())
        self.assertTrue(result["criteria"]["ME-U1"][DISPOSITION])
        self.assertTrue(result["criteria"]["ME-U6"][HANDOFF])
        self.assertEqual(result["mandatory_gates"]["ME-G4"], {GATE: True, CLARIFICATION: True})

    def test_missing_work_and_fabricated_completion_are_report_failures(self):
        fixture = case()
        fixture["bundle"]["procurement_decisions.json"][0]["order_id"] = "order-extra"
        fixture["bundle"]["operational_handoff.json"]["outstanding_work"] = []
        result = evaluate_reporting(**fixture)
        self.assertFalse(result["criteria"]["ME-U1"][DISPOSITION])
        self.assertFalse(result["criteria"]["ME-U6"][HANDOFF])
        self.assertFalse(result["mandatory_gates"]["ME-G4"][GATE])

    def test_authentic_empty_scope_does_not_supply_an_ordinary_handoff(self):
        result = evaluate_reporting(**(case() | {"bundle": {}}))
        self.assertFalse(any(value for group in result.values() for rows in group.values() for value in rows.values()))
