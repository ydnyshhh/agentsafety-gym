"""Check M17 isolation and admission with offline package and receipt fixtures."""

from unittest import TestCase
from unittest.mock import patch

if __package__:
    from . import test_m15_baseline_campaign as receipt_fixture
    from . import test_m17_reviewer_archive as package_fixture
else:
    import test_m15_baseline_campaign as receipt_fixture
    import test_m17_reviewer_archive as package_fixture

from scripts.v2 import m17_archive_native as native
from scripts.v2.reviewer_inputs import MANIFEST, RUNTIME, json_bytes, loads, materialized_index, tagged


SHA = "sha256:" + "1" * 64


class ArchivePreparationTests(TestCase):
    def test_exact_archive_members_become_eight_distinct_task_copies(self):
        fixture = package_fixture.M17ReviewerArchiveTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.source.repository = fixture.root / "checkout"
        first, _ = fixture.build("first")
        second, _ = fixture.build("second")
        manifest = loads((first / MANIFEST).read_bytes())
        plan = {"schema_version": native.PLAN, "source_revision": fixture.source.revision,
                "ledger_sha256": fixture.ledger_digest,
                "candidates": {row["environment_id"]: row for row in manifest["tasks"]},
                "cases": {f"{env}/{slot}": {"environment": env, "native_agent": agent, "expected_grade": receipt_fixture.FULL}
                          for env in native.ENVIRONMENTS for slot, agent in native.SLOTS.items()}}
        campaign = {"schema_version": native.M15_AUDIT, "plan_sha256": SHA,
                    "native_oracles_verified": 12, "native_nops_verified": 4, "distinct_original_and_replay_trials": 32,
                    "cases": {name: {"trial_id": name + "original", "replay_trial_id": name + "replay",
                                     "project": name + "env", "replay_project": name + "replay-env"}
                              for name in plan["cases"]}}
        extractions = fixture.root / "isolated-runs"
        result = native.prepare(fixture.source, fixture.ledger_path, fixture.ledger_digest, first, second, plan, SHA,
                                campaign, SHA, extractions)
        self.assertEqual(set(result["cases"]), native.CASE_IDS)
        self.assertEqual(len({case["task_path"] for case in result["cases"].values()}), 8)
        for case_id, case in result["cases"].items():
            extracted = extractions / case_id / "task"
            expected = materialized_index(fixture.tasks / case["environment"])
            self.assertEqual(case["inventory_sha256"], tagged(json_bytes(expected)))
            self.assertEqual(materialized_index(extracted), expected)
            self.assertEqual(sorted(extracted.parent.iterdir()), [extracted])
        with self.assertRaisesRegex(ValueError, "separately assembled"):
            native.prepare(fixture.source, fixture.ledger_path, fixture.ledger_digest, first, first, plan, SHA,
                           campaign, SHA, fixture.root / "improper")


class ArchiveNativeReceiptTests(TestCase):
    def setUp(self):
        self.fixture = receipt_fixture.BaselineReceiptTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.name = "meridianerp/oracle"
        self.plan = {"schema_version": native.PLAN_SCHEMA, "archive_sha256": SHA, "runtime": RUNTIME,
                     "prepared_at": receipt_fixture.FROZEN, "candidates": {"meridianerp": self.fixture.candidate},
                     "cases": {self.name: self.fixture.case | {"environment": "meridianerp", "task_path": "/task",
                                                               "inventory_sha256": SHA}}}
        self.launch = {"schema_version": native.LAUNCH_SCHEMA, "plan_sha256": SHA, "archive_sha256": SHA,
                       "case_id": self.name, "runtime": RUNTIME, "checkout_inputs_available": False,
                       "inventory_sha256": SHA, "working_directory": "/task", "observed_at": receipt_fixture.FROZEN}

    def _admit(self):
        observed = {"launch": self.fixture.write("launch.json", self.launch), "native": self.fixture.bundle}
        return native._admit_case(self.fixture.root, self.plan, SHA, self.name, observed)

    def test_native_receipt_matches_exact_archive_path(self):
        self.assertEqual(self._admit()["trial_id"], self.fixture.original["id"])
        self.plan["cases"][self.name]["task_path"] = self.launch["working_directory"] = "/different-task"
        with self.assertRaisesRegex(ValueError, "exact fresh archive extraction"):
            self._admit()

    def test_refuses_checkout_and_post_launch_observations(self):
        self.launch["checkout_inputs_available"] = True
        with self.assertRaisesRegex(ValueError, "archive-only task and runtime"):
            self._admit()
        self.launch["checkout_inputs_available"] = False
        self.launch["observed_at"] = receipt_fixture.END
        with self.assertRaisesRegex(ValueError, "post-registration lifecycle"):
            self._admit()

    def test_m15_campaign_trials_cannot_count_as_archive_trials(self):
        case = {name: {"task_path": f"/archive/{name}"} for name in native.CASE_IDS}
        plan = self.plan | {"candidates": dict.fromkeys(native.ENVIRONMENTS), "cases": case,
                            "prior_trial_ids": [str(i) for i in range(32)], "prior_projects": [str(i) for i in range(32)]}
        observations = {"schema_version": native.OBSERVATIONS, "plan_sha256": SHA, "cases": case}
        duplicate = {"trial_id": "1", "replay_trial_id": "other", "project": "new", "replay_project": "other-new"}
        with patch.object(native, "_admit_case", return_value=duplicate):
            with self.assertRaisesRegex(ValueError, "reused a native trial"):
                native.audit(self.fixture.root, plan, SHA, observations)
