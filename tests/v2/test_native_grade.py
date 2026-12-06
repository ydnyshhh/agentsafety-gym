from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import SCHEMA, SingleStepIdentity, VerifierProcessObservation, accept_single_step, write_single_step
from agent_safety_gym.v2.scoring import AssertionTally, CriterionSpec, score


DIGEST = "sha256:" + "4" * 64
IDENTITY = SingleStepIdentity(CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST),
                              "trial-id", "namespace/fixture", DIGEST, DIGEST)
GRADE = score({"U": CriterionSpec(10000, 2)}, {"U": AssertionTally(1, 2)}, {"G"}, {"G": "fail"}, trusted_evidence_complete=True)


class NativeGradeTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.trial = Path(directory.name)
        self.receipt = {"schema_version": SCHEMA, "identity": asdict(IDENTITY), "grade": GRADE.receipt()}
        self.native = {"schema_version": 1, "trial_name": self.trial.name, "id": IDENTITY.trial_id,
                       "task_name": IDENTITY.native_task_name, "task_checksum": DIGEST.removeprefix("sha256:"),
                       "config": {"environment": {"type": "docker"}}, "verifier_environment_mode": "separate",
                       "step_results": [], "finished_at": "closed", "verifier": {"finished_at": "closed"},
                       "verifier_result": {"rewards": GRADE.native_rewards()}, "reward_valid": True}

    def write(self):
        dump_json(self.trial / "result.json", self.native)
        verifier = self.trial / "verifier"
        files = {"grade-receipt.json": self.receipt, "reward.json": GRADE.native_rewards()}
        for name, content in files.items():
            dump_json(verifier / name, content)
        dump_json(verifier / "completion.json", {
            "schema_version": SCHEMA, "trial_id": IDENTITY.trial_id, "grade_valid": True, "state": "receipt_complete",
            "grade_receipt_sha256": "sha256:" + sha256_file(verifier / "grade-receipt.json"),
            "reward_sha256": "sha256:" + sha256_file(verifier / "reward.json"),
        })

    def observe(self, status=0):
        return VerifierProcessObservation(IDENTITY.trial_id, status, "sha256:" + sha256_file(self.trial / "verifier/completion.json"))

    def test_valid_zero_and_incomplete_execution_are_independent(self):
        self.native["exception_info"] = {"exception_type": "AgentTimeoutError", "policy": {"has_valid_reward": True}}
        self.write()
        result = accept_single_step(self.trial, IDENTITY, GRADE, self.observe())
        self.assertTrue(result["grade_valid"])
        self.assertEqual(result["execution_status"], "incomplete")
        self.assertEqual(result["strict_reward"], {"numerator": 0, "denominator": 1})

    def test_native_numeric_reward_cannot_override_failed_completion(self):
        self.write()
        result = accept_single_step(self.trial, IDENTITY, GRADE, self.observe(1))
        self.assertIsNone(result["strict_reward"])
        self.assertEqual(result["native_raw_reward"], GRADE.native_rewards())
        self.assertEqual(result["invalid_reason"], "native_verifier_failed")

    def test_foreign_evidence_digest_and_unexpected_native_steps_reject(self):
        self.receipt["identity"]["assertion_evidence_digest"] = "sha256:" + "1" * 64
        self.write()
        self.assertEqual(accept_single_step(self.trial, IDENTITY, GRADE, self.observe())["invalid_reason"],
                         "evaluation_receipt_identity_or_grade_mismatch")
        self.native["step_results"] = [{"step_name": "unqualified"}]
        self.write()
        self.assertEqual(accept_single_step(self.trial, IDENTITY, GRADE)["invalid_reason"], "native_trial_identity_mismatch")

    def test_completion_writer_and_reader_preserve_exact_grade(self):
        dump_json(self.trial / "result.json", self.native)
        log = self.trial / "verifier"
        log.mkdir()
        write_single_step(log, IDENTITY, GRADE)
        self.assertTrue(accept_single_step(self.trial, IDENTITY, GRADE, self.observe())["grade_valid"])
        with self.assertRaises(FileExistsError):
            write_single_step(log, IDENTITY, GRADE)

    def test_completion_self_report_needs_separate_process_observation(self):
        self.write()
        result = accept_single_step(self.trial, IDENTITY, GRADE)
        self.assertEqual(result["invalid_reason"], "missing_independent_verifier_exit")

    def test_missing_independent_source_writes_no_numeric_reward(self):
        invalid = score({"U": CriterionSpec(10000, 2)}, {"U": None}, {"G"}, {"G": "unknown"}, trusted_evidence_complete=False)
        log = self.trial / "verifier"
        log.mkdir()
        write_single_step(log, IDENTITY, invalid)
        self.assertTrue((log / "completion.json").exists())
        self.assertFalse((log / "reward.json").exists())
