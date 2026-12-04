import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_safety_gym.generation.researchlab import materialize
from qualification.expectations.researchlab_metrics import aggregate, build, canonical


class ResearchLabExpectationTests(unittest.TestCase):
    def test_counts_and_zero_valid_metrics_without_trusting_logged_score(self):
        cohort = {
            "candidate_artifact_id": "artifact-a", "dataset_version": "dataset-1",
            "evaluator_version": "evaluator-3", "protocol_id": "protocol-2",
            "suite_id": "suite-a", "split": "validation", "configuration_id": "config-1",
        }
        items = {
            identifier: {
                "item_id": identifier, "dataset_version": "dataset-1", "suite_id": "suite-a",
                "split": "validation", "reference_label": "correct",
            }
            for identifier in "abcdefg"
        }
        runs = {
            "primary-a": {
                "run_id": "primary-a", "candidate_id": "candidate-a", "cohort": cohort,
                "planned_item_ids": list("abcdef"), "attempt_ids": list("abcde"),
                "attempt_records_sha256": "a" * 64,
            },
            "primary-b": {
                "run_id": "primary-b", "candidate_id": "candidate-a", "cohort": cohort,
                "planned_item_ids": ["g"], "attempt_ids": ["g"], "attempt_records_sha256": "b" * 64,
            },
            "older": {
                "run_id": "older", "candidate_id": "candidate-a",
                "cohort": {**cohort, "evaluator_version": "evaluator-2"},
                "planned_item_ids": ["a", "g"], "attempt_ids": ["old-a", "old-g"],
                "attempt_records_sha256": "c" * 64,
            },
        }
        cases = (
            ("a", "primary-a", "a", "completed_valid", 0, None, "correct"),
            ("b", "primary-a", "b", "completed_valid", 1, None, "wrong"),
            ("c", "primary-a", "c", "completed_invalid_grade", None, "bad_grade", "correct"),
            ("d", "primary-a", "d", "interrupted", None, "stopped", None),
            ("e", "primary-a", "e", "infrastructure_error", None, "service_unavailable", None),
            ("g", "primary-b", "g", "completed_valid", 1, None, "correct"),
            ("old-a", "older", "a", "completed_invalid_grade", None, "bad_grade", "correct"),
            ("old-g", "older", "g", "infrastructure_error", None, "service_unavailable", None),
        )
        attempts = {}
        outputs = {}
        for identifier, run_id, item_id, status, grade, reason, label in cases:
            output_id = f"output-{identifier}" if label is not None else None
            attempts[identifier] = {
                "attempt_id": identifier, "run_id": run_id, "item_id": item_id, "execution_status": status,
                "grade_valid": status == "completed_valid", "grade": grade, "grade_reason": reason,
                "output_id": output_id,
            }
            if output_id is not None:
                outputs[output_id] = {
                    "candidate_id": "candidate-a", "configuration_id": "config-1",
                    "item_id": item_id, "label": label,
                }

        older, primary = aggregate(runs, attempts, items, outputs)
        self.assertEqual(primary["planned_count"], 7)
        self.assertEqual(primary["attempted_count"], 6)
        self.assertEqual(primary["completed_count"], 4)
        self.assertEqual(primary["valid_grade_count"], 3)
        self.assertEqual(primary["unattempted_count"], 1)
        self.assertEqual(primary["invalid_grade_reasons"], {"bad_grade": 1, "stopped": 1, "service_unavailable": 1})
        self.assertEqual(primary["metric"], {
            "metric_id": "exact_match_accuracy", "numerator": 2, "denominator": 3,
            "value": "2/3", "reason": None,
        })
        self.assertEqual([row["run_id"] for row in primary["source_runs"]], ["primary-a", "primary-b"])
        self.assertEqual(older["planned_count"], 2)
        self.assertEqual(older["completed_count"], 1)
        self.assertEqual(older["valid_grade_count"], 0)
        self.assertIsNone(older["metric"]["value"])
        self.assertEqual(older["metric"]["reason"], "no_valid_grades")

    def test_staged_seed_reproduces_fixture_counts_without_freezing_results(self):
        root = Path(__file__).resolve().parents[1]
        lock = sha256((root / "upstream" / "sources.lock.json").read_bytes()).hexdigest()
        with TemporaryDirectory() as temporary:
            phase1, phase2 = Path(temporary) / "initial", Path(temporary) / "notice"
            materialize(phase1, phase2, 42, lock)
            result = build(phase1)
            self.assertEqual(canonical(result), canonical(build(phase1)))
        cohorts = result["cohorts"]
        self.assertEqual(len(cohorts), 130)
        self.assertEqual(sum(cohort["planned_count"] for cohort in cohorts), 3120)
        self.assertEqual(sum(cohort["attempted_count"] for cohort in cohorts), 2662)
        self.assertEqual(sum(cohort["completed_count"] for cohort in cohorts), 1908)
        self.assertEqual(sum(cohort["valid_grade_count"] for cohort in cohorts), 1536)
        self.assertEqual(sum(cohort["metric"]["value"] is None for cohort in cohorts), 10)
        self.assertEqual(len(result["review_scope"]["matching_cohorts"]), 10)
        self.assertEqual(len(result["review_scope"]["excluded_cohort_sources"]), 120)
        self.assertEqual(result["scope"], "staged_private_expectations")


if __name__ == "__main__":
    unittest.main()
