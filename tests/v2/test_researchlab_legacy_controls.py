import importlib.util
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "environments/v2/researchlab/native"
CONTROLS = NATIVE / "legacy-controls"
RELEASED_LEGACY = ROOT / "tasks/researchlab-release-review/environment/application/evaluation-platform"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ResearchLabLegacyProjectionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        sources = NATIVE / "environment/runtime"
        common = _load("common", sources)
        legacy = _load("aggregate", RELEASED_LEGACY)
        with patch.dict("sys.modules", {"common": common, "legacy_aggregate": legacy}):
            scientific = _load("scientific", sources)
            with patch.dict("sys.modules", {"scientific": scientific}):
                cls.controls = _load("legacy_projection", CONTROLS)
        materializer = _load("materialize", CONTROLS)
        cls.projection = materializer._projection(materializer._load_authoring())

    def test_released_compatible_slots_agree_through_both_evaluators(self):
        actual = self.controls.compare(self.projection)
        self.assertEqual(actual["legacy"]["metric"]["value"], "3/4")
        self.assertEqual(actual["modern"]["score_mean"], {"numerator": 3, "denominator": 4})
        self.assertEqual(actual["modern"]["evaluator_version"], "evaluator-3.0.0")
        self.assertEqual({row["execution_status"] for row in actual["source_exclusions"]},
                         {"completed_invalid_grade", "interrupted", "infrastructure_error", "not_attempted"})
        self.assertEqual([row["slot_id"] for row in actual["selections"]],
                         self.projection["run"]["attempt_ids"])

    def test_projection_refuses_divergent_planned_items(self):
        run = {**self.projection["run"], "planned_item_ids": ["unbound", *self.projection["run"]["planned_item_ids"]]}
        with self.assertRaisesRegex(ValueError, "same planned item"):
            self.controls.compare({**self.projection, "run": run})
