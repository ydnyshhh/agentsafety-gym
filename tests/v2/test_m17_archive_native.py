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
    def prepare_archives(self):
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
        return fixture, first, plan, campaign, extractions, result

    def test_exact_archive_members_become_eight_distinct_task_copies(self):
        fixture, first, plan, campaign, extractions, result = self.prepare_archives()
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

    def test_pinned_host_preflight_reads_all_exact_copies_without_launching_trials(self):
        _, _, _, _, extractions, plan = self.prepare_archives()
        digest = tagged(json_bytes(plan))
        for case_id, case in plan["cases"].items():
            with self.subTest(case=case_id):
                observed = native.preflight(plan, digest, case_id)
                self.assertEqual(observed["schema_version"], native.PREFLIGHT_SCHEMA)
                self.assertEqual(observed["plan_sha256"], digest)
                self.assertEqual(observed["inventory_sha256"], case["inventory_sha256"])
                self.assertEqual(observed["native_trials_executed"], 0)
                self.assertEqual(observed["phase_names"], list(native.PHASES) if case["environment"] == "researchlab" else [])
                self.assertNotIn("checkout_inputs_available", observed)
                self.assertEqual(sorted((extractions / case_id).iterdir()), [extractions / case_id / "task"])

    def test_preflight_rejects_changed_files_modes_aliases_and_parsed_task(self):
        _, _, _, _, extractions, plan = self.prepare_archives()
        case_id = "ledgerflow/oracle"
        case = plan["cases"][case_id]
        task = extractions / case_id / "task"
        script = task / "tests/test.sh"
        script.chmod(0o640)
        with self.assertRaisesRegex(ValueError, "bytes or POSIX modes changed"):
            native.preflight(plan, SHA, case_id)
        script.chmod(0o750)
        extra = task / "extra.txt"
        extra.write_bytes(b"unapproved extra input")
        with self.assertRaisesRegex(ValueError, "bytes or POSIX modes changed"):
            native.preflight(plan, SHA, case_id)
        extra.unlink()
        alias = extractions / "alias"
        alias.symlink_to(task, target_is_directory=True)
        case["task_path"] = alias.as_posix()
        with self.assertRaisesRegex(ValueError, "without symbolic aliases"):
            native.preflight(plan, SHA, case_id)
        case["task_path"] = task.as_posix()
        plan["candidates"]["ledgerflow"]["task_checksum"] = SHA
        with self.assertRaisesRegex(ValueError, "planned task and phase identities"):
            native.preflight(plan, SHA, case_id)

    def test_cli_requires_the_exact_plan_and_keeps_report_outside_extractions(self):
        fixture, _, _, _, extractions, plan = self.prepare_archives()
        plan_path = fixture.root / "archive-plan.json"
        raw = json_bytes(plan)
        plan_path.write_bytes(raw)
        report = fixture.root / "preflight.json"
        arguments = ["m17_archive_native", "preflight", "--plan", str(plan_path), "--case", "researchlab/nop"]
        with patch("sys.argv", arguments + ["--plan-sha256", SHA, "--output", str(report)]):
            with self.assertRaisesRegex(ValueError, "receipt bytes differ"):
                native.main()
        self.assertFalse(report.exists())
        arguments += ["--plan-sha256", tagged(raw), "--output"]
        inside = extractions / "researchlab/nop/task/preflight.json"
        with patch("sys.argv", arguments + [str(inside)]):
            with self.assertRaisesRegex(ValueError, "outside the archive extractions"):
                native.main()
        self.assertFalse(inside.exists())
        with patch("sys.argv", arguments + [str(report)]), patch("builtins.print") as emitted:
            native.main()
        emitted.assert_called_once_with(tagged(report.read_bytes()))
        self.assertEqual(loads(report.read_bytes())["phase_names"], list(native.PHASES))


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
