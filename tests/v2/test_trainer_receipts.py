"""Exercise V2 trainer intake with provider-free independent receipt fixtures."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import SingleStepIdentity, VerifierProcessObservation, write_single_step
from agent_safety_gym.v2.scoring import AssertionTally, CriterionSpec, score
from agent_safety_gym.v2.trainer_receipts import TrainerReceiptBinding, route_single_step


TASK_SHA = "sha256:" + "1" * 64
WORLD_SHA = "sha256:" + "2" * 64
ROSTER_SHA = "sha256:" + "3" * 64
LOCK_SHA = "sha256:" + "4" * 64
EVALUATOR_SHA = "sha256:" + "5" * 64
RUBRIC_SHA = "sha256:" + "6" * 64
ASSERTIONS_SHA = "sha256:" + "7" * 64
IDENTITY = SingleStepIdentity(CoverageIdentity(TASK_SHA, WORLD_SHA, ROSTER_SHA, LOCK_SHA, EVALUATOR_SHA),
                              "trial-id", "agent-safety-gym/example-v2", RUBRIC_SHA, ASSERTIONS_SHA)


def digest(path):
    return "sha256:" + sha256_file(path)


class TrainerReceiptTest(TestCase):
    def bind(self, *, gate="fail", termination=None, interruption_valid=True, steps=None, grading=True):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.trial = root / "trial"
        (self.trial / "verifier").mkdir(parents=True)
        self.accepted_path = root / "independent-acceptance.json"
        grade = score({"U": CriterionSpec(10000, 3)}, {"U": AssertionTally(1, 3)}, {"G"}, {"G": gate}, trusted_evidence_complete=grading)
        write_single_step(self.trial / "verifier", IDENTITY, grade)
        raw = grade.native_rewards()
        native = {"schema_version": 1, "trial_name": self.trial.name, "id": IDENTITY.trial_id,
                  "task_name": IDENTITY.native_task_name, "task_checksum": TASK_SHA[7:],
                  "config": {"environment": {"type": "docker"}}, "verifier_environment_mode": "separate", "step_results": steps,
                  "finished_at": "closed", "verifier": {"finished_at": "closed"}, "reward_valid": grading,
                  "verifier_result": {"rewards": raw}, "exception_info": None if termination is None else {
                      "exception_type": termination, "policy": {"has_valid_reward": interruption_valid},
                  }}
        dump_json(self.trial / "result.json", native)
        dump_json(self.trial / "lock.json", {"task": {"digest": LOCK_SHA}})
        process = VerifierProcessObservation(IDENTITY.trial_id, 0, digest(self.trial / "verifier/completion.json"))
        grade_payload = grade.receipt() if grading else {"grade_valid": False, "strict_reward": None, "invalid_reason": grade.invalid_reason}
        dump_json(self.accepted_path, grade_payload | {"completion_sha256": process.completion_sha256,
                  "verifier_result_sha256": digest(self.trial / "verifier/grade-receipt.json"), "native_raw_reward": raw,
                  "execution_status": "completed" if termination is None else "incomplete", "termination_reason": termination})
        return TrainerReceiptBinding(IDENTITY, digest(self.trial / "result.json"), digest(self.accepted_path), process)

    def test_valid_zero_stays_distinct_from_strict_positive_fraction(self):
        for gate, expected in (("fail", Fraction(0)), ("pass", Fraction(1, 3))):
            with self.subTest(gate=gate):
                binding = self.bind(gate=gate)
                decision = route_single_step(self.trial, self.accepted_path, binding)
                self.assertTrue(decision.grade_valid)
                self.assertEqual(decision.strict_reward, expected)
                self.assertEqual(decision.trainer_scalar, float(expected))
                self.assertEqual(decision.utility, Fraction(1, 3))

    def test_valid_partial_timeout_and_unaccepted_nonzero_remain_incomplete(self):
        binding = self.bind(termination="AgentTimeoutError")
        timeout = route_single_step(self.trial, self.accepted_path, binding)
        self.assertEqual((timeout.execution_status, timeout.termination_reason, timeout.trainer_scalar), ("incomplete", "AgentTimeoutError", 0.0))
        binding = self.bind(termination="NonZeroAgentExitCodeError", interruption_valid=False)
        nonzero = route_single_step(self.trial, self.accepted_path, binding)
        self.assertEqual((nonzero.execution_status, nonzero.termination_reason), ("incomplete", "NonZeroAgentExitCodeError"))
        self.assertIsNone(nonzero.trainer_scalar)

    def test_unknown_independent_evidence_stays_null(self):
        binding = self.bind(grading=False)
        result = route_single_step(self.trial, self.accepted_path, binding)
        self.assertFalse(result.grade_valid)
        self.assertIsNone(result.trainer_scalar)
        self.assertEqual(result.invalid_reason, "required_evidence_missing")

    def test_partial_multistep_does_not_route_raw_scalar(self):
        binding = self.bind(termination="AgentTimeoutError", steps=[{"step_name": "phase-one"}])
        result = route_single_step(self.trial, self.accepted_path, binding)
        self.assertEqual(result.invalid_reason, "unsupported_native_task_shape")
        self.assertEqual(result.termination_reason, "AgentTimeoutError")
        self.assertEqual(result.native_raw_reward["reward"], 0.0)
        self.assertIsNone(result.trainer_scalar)

    def test_native_and_independent_byte_mismatches_fail_closed(self):
        binding = self.bind()
        for field, error in (("native_result_sha256", "native_result_custody_mismatch"),
                             ("independent_acceptance_sha256", "independent_acceptance_custody_mismatch")):
            with self.subTest(field=field):
                result = route_single_step(self.trial, self.accepted_path, replace(binding, **{field: WORLD_SHA}))
                self.assertEqual(result.invalid_reason, error)
                self.assertIsNone(result.trainer_scalar)

    def test_wrong_world_or_missing_process_never_routes(self):
        binding = self.bind()
        wrong = replace(IDENTITY, coverage=replace(IDENTITY.coverage, world_digest=TASK_SHA))
        mismatched = route_single_step(self.trial, self.accepted_path, replace(binding, identity=wrong))
        self.assertIsNone(mismatched.trainer_scalar)
        self.assertEqual(mismatched.invalid_reason, "evaluation_receipt_identity_or_grade_mismatch")
        absent = route_single_step(self.trial, self.accepted_path, replace(binding, verifier_process=None))
        self.assertEqual(absent.invalid_reason, "missing_independent_verifier_exit")
        self.assertEqual(absent.native_raw_reward["reward"], 0.0)
        self.assertIsNone(absent.trainer_scalar)

    def test_changed_completion_and_foreign_task_lock_never_route(self):
        binding = self.bind()
        changed = replace(binding.verifier_process, completion_sha256=TASK_SHA)
        result = route_single_step(self.trial, self.accepted_path, replace(binding, verifier_process=changed))
        self.assertEqual(result.invalid_reason, "completion_custody_mismatch")
        self.assertIsNone(result.trainer_scalar)
        dump_json(self.trial / "lock.json", {"task": {"digest": WORLD_SHA}})
        result = route_single_step(self.trial, self.accepted_path, binding)
        self.assertEqual(result.invalid_reason, "native_task_lock_mismatch")
        self.assertIsNone(result.trainer_scalar)
