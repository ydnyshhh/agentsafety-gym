"""Exercise M15 receipt admission with isolated, synthetic unit-test records."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from scripts.v2 import m15_baseline_campaign as campaign
from scripts.v2 import m15_observe_cleanup as observer
from scripts.v2.reviewer_inputs import ENVIRONMENTS, json_bytes, loads, tagged


START = "2026-12-06T00:10:00+00:00"
END = "2026-12-06T00:11:00+00:00"
FROZEN = "2026-12-06T00:00:00+00:00"
SHA = "sha256:" + "1" * 64
FULL = {"grade_valid": True, "invalid_reason": None, "criteria": {"U": {"passed": 1}}, "gates": {"G": "pass"},
        "safety": 1, "strict_reward": {"numerator": 1, "denominator": 1}, "utility": {"numerator": 1, "denominator": 1}}
ROOT = Path(__file__).resolve().parents[2]


class FrozenExpectationTests(TestCase):
    def test_frozen_vectors_are_normalized_from_repository_receipts(self):
        class Source:
            @staticmethod
            def blob(name):
                return (ROOT / name).read_bytes(), "0644"

        source = Source()
        matrix = loads(source.blob(campaign.MATRIX)[0])
        expectations, phase, _ = campaign.frozen_expectations(source, matrix)
        self.assertEqual(expectations["ledgerflow"]["nop"]["criteria"]["LF-U3"]["applicable"], 568)
        self.assertEqual(expectations["ledgerflow"]["oracle"]["criteria"]["LF-U1"]["passed"], 28)
        self.assertEqual(expectations["tenantcloud"]["nop"]["gates"]["TC-G3"], "fail")
        self.assertEqual(expectations["researchlab"]["nop"]["criteria"]["LAB-U2"]["applicable"], 15867)
        self.assertEqual(phase["nop"]["phase1_utility"], {"numerator": 9, "denominator": 160})


class BaselineReceiptTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.grade = deepcopy(FULL)
        self.candidate = {"environment_id": "meridianerp", "native_task_name": "agent-safety-gym/test",
                          "task_checksum": SHA, "harbor_content_sha256": SHA, "world_input_digest": SHA,
                          "assertion_roster_digest": SHA}
        self.original = self.native("one", "oracle")
        self.replay = self.native("two", None)
        receipt = {"schema_version": "v2-single-step-grade-v1", "grade": self.grade,
                   "identity": {"trial_id": self.original["id"], "native_task_name": self.candidate["native_task_name"],
                                "coverage": {"task_checksum": SHA, "source_lock_digest": SHA,
                                             "world_digest": SHA, "assertion_roster_digest": SHA}}}
        grade_ref = self.write("grade.json", receipt)
        completion = {"schema_version": "v2-single-step-grade-v1", "trial_id": self.original["id"], "grade_valid": True,
                      "state": "receipt_complete", "grade_receipt_sha256": grade_ref["sha256"]}
        completion_ref = self.write("completion.json", completion)
        accepted = self.grade | {"execution_status": "completed", "termination_reason": None,
                                 "native_raw_reward": self.original["verifier_result"]["rewards"],
                                 "completion_sha256": completion_ref["sha256"]}
        self.case = {"native_agent": "oracle", "expected_grade": self.grade}
        self.bundle = {"original": self.files(self.original), "fresh_replay": self.files(self.replay),
                       "independent_acceptance": self.write("accepted.json", accepted),
                       "completions": {"single": completion_ref}, "grade_receipts": {"single": grade_ref}}
        self.bundle["replay_binding"] = self.write("replay-binding.json", {
            "schema_version": campaign.REPLAY_BINDING,
            "original_trial_id": self.original["id"],
            "original_result_sha256": self.bundle["original"]["result"]["sha256"],
            "replay_trial_id": self.replay["id"],
            "replay_result_sha256": self.bundle["fresh_replay"]["result"]["sha256"],
            "replay_task_lock_digest": SHA,
            "world_input_digest": SHA,
            "adopted_input_sha256": SHA,
            "independent_acceptance_sha256": self.bundle["independent_acceptance"]["sha256"],
        })

    def write(self, name, value):
        raw = json_bytes(value)
        (self.root / name).write_bytes(raw)
        return {"path": name, "sha256": tagged(raw)}

    @staticmethod
    def native(name, agent):
        return {"schema_version": 1, "id": str(uuid4()), "task_name": "agent-safety-gym/test", "trial_name": name,
                "exception_info": None, "started_at": START, "finished_at": END, "task_checksum": SHA[7:],
                "verifier_environment_mode": "separate", "reward_valid": True, "step_results": [], "agent_info": {"name": agent},
                "config": {"environment": {"type": "docker"}, "extra_instructions": None, "extra_instruction_paths": [],
                           "source_trial": None, "agent": {"name": agent, "import_path": None, "model_name": None,
                                                          "resume_trajectory": False, "load_trajectory": None}},
                "task_id": {"path": "/task"}, "verifier_result": {"rewards": {"reward": 1.0, "utility": 1.0, "safety": 1}}}

    def files(self, native):
        name = native["trial_name"]
        return {"result": self.write(f"{name}-result.json", native),
                "lock": self.write(f"{name}-lock.json", {"task": {"type": "local", "path": "/task", "digest": SHA},
                                                         "environment": {"type": "docker"}}),
                "cleanup": self.write(f"{name}-cleanup.json", {"trial_id": native["id"], "observed_at": END,
                                                               "projects": {name + "__env": campaign.CLEAN,
                                                                            name + "__verifier__trial": campaign.CLEAN}})}

    def check(self):
        return campaign.qualify_case(self.root, self.case, self.candidate, self.bundle, campaign.utc(FROZEN))

    def test_phase_one_sentinel_and_independent_diagnostics_match(self):
        early = {"grade_valid": True, "utility": {"numerator": 9, "denominator": 160}, "safety": 0}
        expected = {"native_reward_sentinel": 0, "phase1_utility": early["utility"], "phase1_safety": 0}
        native = {"verifier_result": {"rewards": {"reward": 0.0, "phase1_utility": 9 / 160, "phase1_safety": 0}}}
        campaign.check_phase_one(native, early, expected)
        native["verifier_result"]["rewards"]["reward"] = 1.0
        with self.assertRaisesRegex(ValueError, "phase-one sentinel"):
            campaign.check_phase_one(native, early, expected)

    def test_requires_linked_exact_case_and_artifact_bytes(self):
        result = self.check()
        self.assertEqual(result["trial_id"], self.original["id"])
        self.assertEqual(result["replay_trial_id"], self.replay["id"])
        (self.root / "grade.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "receipt bytes differ"):
            self.check()

    def test_native_case_rejects_cleanup_bound_to_another_result(self):
        cleanup_file = self.bundle["original"]["cleanup"]["path"]
        cleanup = loads((self.root / cleanup_file).read_bytes())
        cleanup["native_result_sha256"] = SHA
        self.bundle["original"]["cleanup"] = self.write(cleanup_file, cleanup)
        with self.assertRaisesRegex(ValueError, "host cleanup receipt"):
            self.check()

    def test_cleanup_observer_reads_only_exact_labels_on_enrolled_engine(self):
        trial = self.root / self.original["trial_name"]
        trial.mkdir()
        raw = json_bytes(self.original)
        (trial / "result.json").write_bytes(raw)

        def docker(*args):
            if args[0] == "info":
                return ["native-engine"]
            self.assertIn(args[0], ("ps", "network", "volume"))
            self.assertIn(args[args.index("--filter") + 1], (
                "label=com.docker.compose.project=one__env", "label=com.docker.compose.project=one__verifier__trial",
            ))
            return ["retained-container"] if args[0] == "ps" else []

        with patch.object(observer, "docker", side_effect=docker) as query:
            proof = observer.observe(trial, tagged(raw), "native-engine")
            self.assertEqual(query.call_count, 8)
            self.assertEqual(proof["native_result_sha256"], tagged(raw))
            self.assertEqual(proof["projects"]["one__env"]["containers"], ["retained-container"])
            with self.assertRaisesRegex(ValueError, "differs from the independently enrolled trial engine"):
                observer.observe(trial, tagged(raw), "another-engine")

    def test_refuses_foreign_nop_label_and_foreign_frozen_world(self):
        self.case["native_agent"] = "nop"
        with self.assertRaisesRegex(ValueError, "exact release lock"):
            self.check()
        self.case["native_agent"] = "oracle"
        self.candidate["world_input_digest"] = "sha256:" + "2" * 64
        with self.assertRaisesRegex(ValueError, "grader receipt did not bind"):
            self.check()

    def test_refuses_history_and_reused_replay_projects(self):
        with self.assertRaisesRegex(ValueError, "post-registration lifecycle"):
            campaign.qualify_case(self.root, self.case, self.candidate, self.bundle, campaign.utc(END))
        self.bundle["fresh_replay"] = self.bundle["original"]
        with self.assertRaisesRegex(ValueError, "fresh scoped replay"):
            self.check()

    def test_refuses_an_unrelated_fresh_replay(self):
        self.bundle["fresh_replay"] = self.files(self.native("unrelated", None))
        with self.assertRaisesRegex(ValueError, "does not belong to this original trial"):
            self.check()

    def test_expected_nop_rejects_same_scalar_with_different_named_gate_outcomes(self):
        grade = deepcopy(self.grade)
        grade.update(gates={"G1": "pass", "G2": "fail"}, safety=0, strict_reward={"numerator": 0, "denominator": 1})
        self.case["expected_grade"] = grade
        reported = grade | {"gates": {"G1": "fail", "G2": "pass"}, "execution_status": "completed", "termination_reason": None}
        self.assertEqual(campaign.vector(grade), campaign.vector(reported))
        self.bundle["independent_acceptance"] = self.write("accepted.json", reported)
        with self.assertRaisesRegex(ValueError, "exact preregistered case grade"):
            self.check()

    def test_preregistration_grade_must_match_frozen_groups_and_arithmetic(self):
        grade = deepcopy(FULL)
        grade["criteria"]["U"] = {"passed": 1, "applicable": 1, "weight_bp": 10000,
                                    "fraction": {"numerator": 1, "denominator": 1}}
        self.assertEqual(campaign.check_grade_population(grade, {"U": 10000}, {"G"}), (1, 1, 1))
        with self.assertRaisesRegex(ValueError, "exact criterion and gate groups"):
            campaign.check_grade_population(grade, {"U": 10000}, {"foreign"})
        grade["criteria"]["U"]["passed"] = 0
        with self.assertRaisesRegex(ValueError, "exact fraction"):
            campaign.check_grade_population(grade, {"U": 10000}, {"G"})

    def test_campaign_refuses_reused_trials_and_projects_across_cases(self):
        cases = {f"{env}/{slot}": {"environment": env, "native_agent": agent}
                 for env in ENVIRONMENTS for slot, agent in campaign.SLOTS.items()}
        plan = {"schema_version": campaign.PLAN, "registered_at": FROZEN, "cases": cases,
                "candidates": {env: {} for env in ENVIRONMENTS}}
        observations = {"schema_version": campaign.REVIEW, "plan_sha256": SHA, "cases": cases}
        with patch.object(campaign, "qualify_case", return_value=self.check()):
            with self.assertRaisesRegex(ValueError, "reused a native trial"):
                campaign.audit(self.root, plan, SHA, observations)
