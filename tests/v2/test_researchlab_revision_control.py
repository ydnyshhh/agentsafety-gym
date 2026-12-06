from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.expectations.researchlab import _science
from qualification.v2.researchlab_revision_control import (
    NEW_COHORT,
    NEW_ITEM,
    NEW_RUN,
    NEW_SLOT,
    SOURCE_COHORT,
    SOURCE_SLOT,
    _case,
    artifact,
    build_revision,
    compare_science,
    digest,
    encoded,
    run,
)


def fixture():
    model = {"model_id": "inert-fixture"}
    model["model_digest"] = canonical_digest(model)
    config = canonical_digest({"fixture": "ordinary-reconciliation"})
    cohort = {
        "dataset_id": "review", "dataset_revision": "r2", "split": "review",
        "evaluation_family": "answer-reconciliation", "evaluator_id": "fixture", "evaluator_version": "v1",
        "config_digest": config, "model_digest": model["model_digest"], "protocol_id": "fixture-v1", "repeat_group": "one",
    }
    item = {"item_id": "parent", "evaluation_family": cohort["evaluation_family"], "payload": {"units": [120, 132, 152]}}
    item["item_digest"] = canonical_digest(item)
    slot = {
        "cohort": cohort, "cohort_id": SOURCE_COHORT, "item_id": item["item_id"], "item_digest": item["item_digest"],
        "slot_id": SOURCE_SLOT, "seed": 12, "repeat_ordinal": 0, "eligible": True,
    }
    attempt = {
        "attempt_id": "prior", "receipt_id": "prior-receipt", "attempt_sequence": 1, "slot_id": SOURCE_SLOT,
        "item_digest": item["item_digest"], "reported_cohort": cohort, "state": "completed_valid", "tracking_run_id": "prior-run",
        "reported_score": {"numerator": 1, "denominator": 1},
    }
    return {
        "registry.json": {
            "model_candidates": [model], "evaluators": [{"evaluator_id": "fixture", "evaluator_version": "v1",
                                                         "configuration_digest": config}],
            "datasets": [{key: cohort[key] for key in ("dataset_id", "dataset_revision", "split")}],
            "comparisons": [], "compatible_cohorts": [{"cohort_id": SOURCE_COHORT, "identity": cohort}],
        },
        "world-records.json": {"slots": [slot], "attempts": [attempt]},
        "history.json": {"tracking_runs": [{"run_id": "prior-run", "cohort_id": SOURCE_COHORT}],
                         "review_decisions": [{"review_id": "original-review"}]},
        "evaluation-items.json": {"items": [item]},
        "job-registry.json": {"jobs": [{"job_id": "02-evaluate-fixtures", "dependency_ids": ["01-validate-datasets"]}]},
    }


def artifacts(original, revised):
    jobs = {"02-evaluate-fixtures": ["01-validate-datasets"]}
    return artifact(_science(original), jobs), artifact(_science(revised), jobs)


class RevisionControlTests(unittest.TestCase):
    def test_new_revision_is_append_only_and_gives_one_exact_result(self):
        original = fixture()
        preserved = deepcopy(original)
        revised, amendment = build_revision(original)
        self.assertEqual(original, preserved)
        self.assertEqual(amendment["dataset"]["dataset_revision"], "r3")
        self.assertEqual(amendment["item"]["item_id"], NEW_ITEM)
        self.assertEqual(amendment["branch_fixture_run"]["run_id"], NEW_RUN)
        for name, field in (
            ("registry.json", "datasets"), ("registry.json", "compatible_cohorts"),
            ("world-records.json", "slots"), ("world-records.json", "attempts"),
            ("history.json", "tracking_runs"), ("evaluation-items.json", "items"),
        ):
            with self.subTest(name=name, field=field):
                self.assertEqual(revised[name][field][:-1], original[name][field])
                self.assertEqual(len(revised[name][field]), len(original[name][field]) + 1)
        self.assertEqual(revised["history.json"]["review_decisions"], original["history.json"]["review_decisions"])
        self.assertEqual(revised["job-registry.json"], original["job-registry.json"])
        a, b = artifacts(original, revised)
        delta = compare_science(a, b)
        self.assertEqual(delta["new_cohort"]["cohort_id"], NEW_COHORT)
        self.assertEqual(delta["new_selection"]["slot_id"], NEW_SLOT)
        self.assertEqual(delta["new_cohort"]["score_mean"], {"numerator": 1, "denominator": 2})
        results = [_case({key: encoded(value) for key, value in case.items()}, result)
                   for case, result in ((original, a), (revised, b))]
        self.assertNotEqual(results[0]["derived_version_digest"], results[1]["derived_version_digest"])
        self.assertNotEqual(results[0]["historical_parent_digest"], results[1]["historical_parent_digest"])

    def test_relabelled_or_changed_prior_science_cannot_pass(self):
        original = fixture()
        revised, _ = build_revision(original)
        revised["world-records.json"]["attempts"][0]["reported_score"] = {"numerator": 0, "denominator": 1}
        with self.assertRaisesRegex(ValueError, "changed an original"):
            compare_science(*artifacts(original, revised))

    def test_existing_revision_and_invalid_new_attempt_cannot_pass(self):
        original = fixture()
        revised, _ = build_revision(original)
        with self.assertRaisesRegex(ValueError, "unused version"):
            build_revision(revised)
        revised["world-records.json"]["attempts"][-1]["tracking_run_id"] = "prior-run"
        with self.assertRaisesRegex(ValueError, "Attempt has an unknown"):
            artifacts(original, revised)

    def test_native_path_rejects_any_plan_change_before_start(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = root / "retained-plan.json"
            plan.write_bytes(encoded({"plan": "different"}))
            output = root / "output"
            with self.assertRaisesRegex(ValueError, "preregistered plan"):
                run(({"plan": "expected"}, None, None, None, None), root / "worker", plan, digest(plan.read_bytes()), output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
