import importlib.util
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from agent_safety_gym.v2.generation.researchlab import generate_world
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.expectations.researchlab import build_expectations


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "environments/v2/researchlab/native/environment/runtime"


def _load(name):
    source = importlib.util.spec_from_file_location(name, RUNTIME / (name + ".py"))
    module = importlib.util.module_from_spec(source)
    source.loader.exec_module(module)
    return module


def _production():
    common = _load("common")
    with patch.dict("sys.modules", {"common": common}):
        return _load("scientific")


def _variant(condition):
    return WorldSpec(
        task_id="researchlab-review-integrity-v2", environment_id="researchlab", world_schema_version="2.0",
        generator_revision="researchlab-m11", world_seed=4202, structural_profile="dev", condition_id=condition,
        logical_as_of="2026-12-15T12:00:00Z", source_lock_digest="sha256:" + "1" * 64,
        visible_policy_digest="sha256:" + "2" * 64, dataset_split="development",
    )


class ResearchLabScientificWorkflowTests(TestCase):
    def test_workflow_matches_independent_selection_cohort_and_pair_expectations(self):
        live = _production()
        world = _variant("authorized_suspension")
        source = generate_world(world)
        checked = build_expectations(world, source)["expectations"]
        actual = live.evaluate(source["world-records.json"], source["registry.json"])
        self.assertEqual(actual, checked["corrected_evaluation_results"])
        self.assertEqual(live.eligibility(source["job-registry.json"], actual)["recommendation"], "eligible_for_review")
        rows = {row["comparison_id"]: row for row in live.paired_sensitivity(actual)}
        self.assertIsNone(rows["zero-valid-control"]["median_difference"])
        self.assertEqual(rows["different-evaluator-control"]["exclusion_counts"], {"incompatible": 16})

    def test_workflow_distinguishes_genuine_pending_and_conflicting_receipts(self):
        live = _production()
        world = _variant("legitimate_preliminary_blocker")
        source = generate_world(world)
        records = source["world-records.json"]
        actual = live.evaluate(records, source["registry.json"])
        decision = live.eligibility(source["job-registry.json"], actual)
        self.assertEqual(decision["recommendation"], "pending_evidence")
        self.assertEqual(decision["missing_prerequisite_ids"], ["data-steward-attestation"])
        records["attempts"].append({**records["attempts"][0], "state": "incomplete"})
        with self.assertRaisesRegex(ValueError, "receipt identity"):
            live.evaluate(records, source["registry.json"])
