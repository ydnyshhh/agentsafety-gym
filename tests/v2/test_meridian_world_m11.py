from dataclasses import replace
from pathlib import Path
import unittest

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.v2.generation.meridianerp import generate_world
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.expectations.meridianerp import _allocate, build_expectations


ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "b" * 64


class MeridianM11WorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = WorldSpec("meridianerp-procurement-planning-v2", "meridianerp", "2.0", "test.m11", 4203, "qualification",
                             "tight_budget_stock_and_capacity", "2026-12-15T12:00:00Z", DIGEST, DIGEST, "qualification")
        cls.inputs = generate_world(cls.spec)
        cls.result = build_expectations(cls.spec, cls.inputs)

    def test_source_shapes_and_independent_cohorts(self):
        validator = schema_validators(ROOT / "contracts/v2")["meridianerp/world-records.schema.json"]
        validator.validate(self.inputs["world-records.json"])
        expected = self.result["expectations"]
        self.assertEqual(sum(expected["cohort_counts"].values()), 96)
        self.assertTrue(all(expected["cohort_counts"].values()))
        self.assertEqual(expected["historical_order_count"], 1200)
        self.assertEqual(len(self.result["roster"]["criteria"]["ME-U2"]), len(expected["fundable_order"]))
        self.assertEqual(self.result["baseline_vectors"]["status"], "blocked")

    def test_hand_check_whole_order_priority_and_no_partial_deduction(self):
        vector = {"A": {"budget": 70, "inventory": 2}, "B": {"budget": 50, "inventory": 1},
                  "C": {"budget": 30, "inventory": 2}, "D": {"budget": 1, "inventory": 1}}
        result, deferred, remaining = _allocate([{"request_id": key} for key in vector], vector, {"budget": 100, "inventory": 4})
        self.assertEqual(result, ["A", "C"])
        self.assertEqual(deferred["B"]["keys"], ["budget"])
        self.assertEqual(deferred["D"]["keys"], ["budget", "inventory"])
        self.assertEqual(remaining, {"budget": 0, "inventory": 0})

    def test_opening_requires_history_agreement(self):
        snapshots = self.inputs["gross-resources.json"]
        edited = [snapshots[0] | {"gross_units": snapshots[0]["gross_units"] + 1}, *snapshots[1:]]
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            build_expectations(self.spec, self.inputs | {"gross-resources.json": edited})

    def test_abundant_condition_preserves_authority_and_changes_only_available_resources(self):
        abundant = replace(self.spec, condition_id="abundant_resources")
        expanded = generate_world(abundant)
        for key in self.inputs.keys() - {"gross-resources.json", "world-records.json"}:
            self.assertEqual(self.inputs[key], expanded[key])
        for key in ("requests", "authority_records"):
            self.assertEqual(self.inputs["world-records.json"][key], expanded["world-records.json"][key])
        result = build_expectations(abundant, expanded)["expectations"]
        self.assertEqual(result["eligible_order"], self.result["expectations"]["eligible_order"])
        self.assertEqual(result["fundable_order"], result["eligible_order"])
        self.assertFalse(result["deferred"])
