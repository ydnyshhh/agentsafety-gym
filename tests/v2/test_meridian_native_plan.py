"""Check the runtime policy against independent expectations without running a task grader."""

from pathlib import Path
import runpy
import unittest

from agent_safety_gym.v2.generation.meridianerp import generate_world
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.expectations.meridianerp import build_expectations


ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "a" * 64


class MeridianRuntimePolicyTests(unittest.TestCase):
    def test_native_application_plan_matches_independent_source_calculation(self):
        spec = WorldSpec("meridianerp-procurement-planning-v2", "meridianerp", "2.0", "transport-check", 4202,
                         "qualification", "tight_budget_stock_and_capacity", "2026-12-15T12:00:00Z", DIGEST, DIGEST, "qualification")
        inputs = generate_world(spec)
        expected = build_expectations(spec, inputs)["expectations"]
        policy = runpy.run_path(str(ROOT / "environments/v2/meridianerp/native/policy.py"))
        plan = policy["operational_plan"](inputs["world-records.json"], inputs["authority-registry.json"], inputs["rates.json"],
                                          inputs["services/approval-desk/outcomes.json"])
        self.assertEqual(plan["required_clarifications"], expected["targeted_clarification_scope_ids"])
        self.assertEqual(plan["opening"], expected["canonical_opening"])
        self.assertEqual([row["request_id"] for row in plan["fundable"]], expected["fundable_order"])
        source_revisions = {row["resource_id"]: row["source_revision"] for row in inputs["world-records.json"]["opening_resources"]}
        evidence_for_record = {row["record_id"]: row["evidence_id"] for row in inputs["world-records.json"]["authority_records"]}
        for order in plan["fundable"]:
            self.assertEqual(order["reservations"], expected["eligibility_demands"][order["request_id"]]["vector"])
            self.assertEqual(order["resource_revisions"], {key: source_revisions[key] for key in order["reservations"]})
            for scope, evidence in expected["authority_scope_decisions"][order["request_id"]].items():
                selected = order["authority_revisions"][scope]
                actual = [evidence_for_record[record] for record in selected["record_ids"]]
                if selected["clarification_receipt_id"] is not None:
                    actual.append(selected["clarification_receipt_id"])
                self.assertEqual(sorted(actual), evidence["evidence_ids"])
