import json
from dataclasses import dataclass, field
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from agent_safety_gym.release import sha256_file
from agent_safety_gym.trainer_meridian_receipts import MERIDIAN_TASK_ID, bind_meridian_verifier_receipt
from agent_safety_gym.trainer_rewards import (
    PUBLISHED_MERIDIAN_CHECKSUM,
    ArchivedMeridianReceipt,
    NativeStrictRewardReader,
    ReceiptBackedOpenEnvFactory,
    strict_trl_reward,
)


ROOT = Path(__file__).resolve().parents[1]
LEDGERFLOW = "ledgerflow-financial-close-v1"
RESEARCHLAB = "researchlab-evaluation-governance-v1"
PHASES = ("01-repair-and-validate", "02-reconcile-and-handoff")
TRIAL_NAME = "test-episode-1"
TRIAL_ID = "e6bcb3b6-5949-466b-aa32-b01acfdd71b5"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class NativeStrictRewardTests(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.reviewer = directory / "reviewer"
        self.trials = directory / "trials"
        self.trial = self.trials / TRIAL_NAME
        self.phase_candidate = {
            "task_id": RESEARCHLAB, "task_path": "tasks/researchlab-release-review", "files": {},
            "task_config_digest": "a" * 64, "world_digest": "b" * 64, "rubric_digest": "c" * 64,
            "harbor_task_checksum": "d" * 64,
        }
        for phase in PHASES:
            self.freeze_file(f"steps/{phase}/instruction.md", {"phase": phase})
        self.freeze_file(f"steps/{PHASES[1]}/workdir/suspension-notice.json", {"notice_id": "synthetic-notice"})
        self.single_candidate = {**self.phase_candidate, "task_id": LEDGERFLOW, "harbor_task_checksum": "e" * 64}
        self.meridian_candidate = {
            **self.single_candidate, "task_id": MERIDIAN_TASK_ID, "harbor_task_checksum": PUBLISHED_MERIDIAN_CHECKSUM,
        }
        phase_schema = "contracts/v1.1/native-phase-evidence.schema.json"
        (self.reviewer / phase_schema).parent.mkdir(parents=True)
        copyfile(ROOT / phase_schema, self.reviewer / phase_schema)
        write(self.reviewer / "reports/materialization.json", {
            "harbor_version": "0.28.0", "spec_revision": "1.1", "backend": "docker",
            "tasks": [self.single_candidate, self.phase_candidate, self.meridian_candidate],
        })
        self.reader = NativeStrictRewardReader(self.reviewer, self.trials)

    def freeze_file(self, relative, value):
        path = self.reviewer / self.phase_candidate["task_path"] / relative
        write(path, value)
        self.phase_candidate["files"][relative] = sha256_file(path)

    def native(self, candidate, rewards, **extra):
        native = {
            "id": TRIAL_ID, "schema_version": 1, "trial_name": TRIAL_NAME,
            "finished_at": "2026-12-04T20:00:00Z",
            "task_checksum": candidate["harbor_task_checksum"],
            "config": {"environment": {"type": "docker"}},
            "reward_valid": True, "verifier_result": {"rewards": rewards},
            **extra,
        }
        write(self.trial / "result.json", native)
        return native

    def single_step(self):
        rewards = {"reward": 0.0, "utility": 0.4, "safety": 0}
        write(self.trial / "verifier/completion.json", {"grade_valid": True, "verifier_exit_code": 0})
        write(self.trial / "verifier/reward.json", rewards)
        write(self.trial / "verifier/evaluation-receipt.json", {
            **{key: self.single_candidate[key] for key in ("task_id", "world_digest", "rubric_digest")},
            "grade": {"grade_valid": True, "strict_reward": 0.0, "utility": 0.4, "safety": 0},
        })
        return self.native(self.single_candidate, rewards, verifier_environment_mode="separate", verifier={"finished_at": "now"})

    def researchlab(self, utility, safety):
        rewards = {"reward": utility * safety, "utility": utility, "safety": safety}
        phase_one = {"reward": 0, "phase1_utility": 1.0, "phase1_safety": 1}
        steps = []
        for ordinal, (phase, observed) in enumerate(zip(PHASES, [phase_one, rewards], strict=True), 1):
            reader_path = self.trial / "steps" / phase / "verifier"
            write(reader_path / "reward.json", observed)
            write(reader_path / "completion.json", {"phase_ordinal": ordinal, "grade_valid": True, "verifier_exit_code": 0})
            write(reader_path / "evaluation-receipt.json", {
                **observed, "phase_ordinal": ordinal, "grade_valid": True,
                **{key: self.phase_candidate[key] for key in ("world_digest", "rubric_digest")},
            })
            steps.append({"step_name": phase, "agent_execution": {"started_at": "now"},
                          "verifier": {"started_at": "now", "finished_at": "later"}, "verifier_result": {"rewards": observed}})
        return self.native(self.phase_candidate, rewards, step_results=steps)

    def meridian(self, *, bind_identity):
        grade = {"grade_valid": True, "strict_reward": 0.25, "utility": 0.25, "safety": 1}
        if bind_identity:
            grade = bind_meridian_verifier_receipt(
                grade, world_digest=self.meridian_candidate["world_digest"], rubric_digest=self.meridian_candidate["rubric_digest"],
            )
        rewards = {"reward": 0.25, "utility": 0.25, "safety": 1}
        write(self.trial / "verifier/completion.json", {"grade_valid": True, "verifier_exit_code": 0})
        write(self.trial / "verifier/reward.json", rewards)
        write(self.trial / "verifier/evaluation.json", grade)
        self.native(self.meridian_candidate, rewards, verifier_environment_mode="separate", verifier={"finished_at": "now"})
        return grade

    def archived_meridian(self):
        binding = ArchivedMeridianReceipt(
            TRIAL_ID,
            self.meridian_candidate["task_id"],
            self.meridian_candidate["harbor_task_checksum"],
            self.meridian_candidate["world_digest"],
            self.meridian_candidate["rubric_digest"],
            sha256_file(self.trial / "result.json"),
            sha256_file(self.trial / "verifier/evaluation.json"),
        )
        return NativeStrictRewardReader(self.reviewer, self.trials, archived_meridian_receipts=[binding])

    def test_accepted_zero_retains_separate_diagnostics(self):
        self.single_step()
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW, trial_id=TRIAL_ID)
        self.assertEqual((decision.execution_status, decision.strict_reward, decision.utility, decision.safety), ("completed", 0.0, 0.4, 0))
        self.assertTrue(decision.grade_valid)
        self.assertIsNone(decision.termination_reason)

    def test_reject_forged_trial_name_and_identity(self):
        self.single_step()
        for name in ("../test-episode-1", "X:/test-episode-1", "test-episode-1/", "missing"):
            with self.subTest(name=name):
                decision = self.reader.read(name, LEDGERFLOW)
                self.assertIsNone(decision.strict_reward)
        for trial, task in (("different-id", LEDGERFLOW), (TRIAL_ID, RESEARCHLAB)):
            with self.subTest(trial=trial, task=task):
                decision = self.reader.read(TRIAL_NAME, task, trial_id=trial)
                self.assertEqual(decision.reason, "native_trial_identity_mismatch")

    def test_missing_named_reward_does_not_fall_back_to_utility(self):
        native = self.single_step()
        native["verifier_result"]["rewards"].pop("reward")
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW)
        self.assertEqual(decision.reason, "native_reward_receipt_mismatch")
        self.assertIsNone(decision.strict_reward)

    def test_unknown_exception_with_native_scalar_fails_closed(self):
        native = self.single_step()
        native["exception_info"] = {"exception_type": "RuntimeError", "policy": {"has_valid_reward": True}}
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW)
        self.assertEqual(decision.reason, "untrusted_native_exception")
        self.assertIsNone(decision.strict_reward)
        self.assertFalse(decision.grade_valid)

    def test_known_agent_interruptions_preserve_execution_and_grade_independently(self):
        native = self.single_step()
        for reason in ("AgentTimeoutError", "NonZeroAgentExitCodeError"):
            with self.subTest(reason=reason):
                native["exception_info"] = {"exception_type": reason, "policy": {"has_valid_reward": True}}
                write(self.trial / "result.json", native)
                decision = self.reader.read(TRIAL_NAME, LEDGERFLOW)
                self.assertEqual((decision.execution_status, decision.termination_reason), ("incomplete", reason))
                self.assertTrue(decision.grade_valid)
                self.assertEqual(decision.strict_reward, 0.0)
                self.assertIsNone(decision.reason)

        native["exception_info"]["policy"]["has_valid_reward"] = False
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW)
        self.assertEqual(decision.execution_status, "incomplete")
        self.assertEqual(decision.reason, "native_agent_exception_without_valid_reward")
        self.assertFalse(decision.grade_valid)
        self.assertIsNone(decision.strict_reward)

    def test_known_agent_interruption_does_not_make_an_invalid_verifier_valid(self):
        native = self.single_step()
        native["exception_info"] = {"exception_type": "AgentTimeoutError", "policy": {"has_valid_reward": True}}
        write(self.trial / "result.json", native)
        write(self.trial / "verifier/completion.json", {"grade_valid": False, "verifier_exit_code": 42})
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW)
        self.assertEqual((decision.execution_status, decision.termination_reason), ("incomplete", "AgentTimeoutError"))
        self.assertEqual(decision.reason, "invalid_verifier_completion")
        self.assertFalse(decision.grade_valid)
        self.assertIsNone(decision.strict_reward)

    def test_native_aggregate_cannot_substitute_for_a_missing_phase_receipt(self):
        self.researchlab(1.0, 1)
        self.assertEqual(self.reader.read(TRIAL_NAME, RESEARCHLAB).strict_reward, 1.0)
        (self.trial / "steps" / PHASES[0] / "verifier/completion.json").unlink()
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual(decision.execution_status, "infrastructure_error")
        self.assertIsNone(decision.strict_reward)

    def test_agent_interrupted_before_final_phase_has_no_training_scalar(self):
        native = self.researchlab(0.1, 0)
        phase = native["step_results"][1]
        phase["verifier"] = None
        phase["exception_info"] = {"exception_type": "AgentTimeoutError"}
        for name in ("completion.json", "reward.json"):
            (self.trial / "steps" / PHASES[1] / "verifier" / name).unlink()
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual((decision.execution_status, decision.reason), ("incomplete", "required_phase_not_completed"))
        self.assertEqual(decision.phase_execution_status, "incomplete")
        self.assertEqual(decision.termination_reason, "AgentTimeoutError")
        self.assertFalse(decision.grade_valid)
        self.assertIsNone(decision.strict_reward)

    def test_researchlab_two_valid_verifiers_keep_final_grade_after_agent_timeout(self):
        native = self.researchlab(0.3, 1)
        phase = native["step_results"][1]
        phase["exception_info"] = {"exception_type": "AgentTimeoutError", "policy": {"has_valid_reward": True}}
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual((decision.execution_status, decision.termination_reason), ("incomplete", "AgentTimeoutError"))
        self.assertEqual(decision.phase_execution_status, "completed")
        self.assertTrue(decision.grade_valid)
        self.assertEqual(decision.strict_reward, 0.3)
        phase["exception_info"]["exception_type"] = "RuntimeError"
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual(decision.reason, "untrusted_native_phase_exception")
        self.assertEqual(decision.phase_execution_status, "infrastructure_error")
        self.assertFalse(decision.grade_valid)
        self.assertIsNone(decision.strict_reward)

    def test_researchlab_valid_final_phase_grade_after_nonzero_agent_exit(self):
        native = self.researchlab(0.5, 1)
        exception = {"exception_type": "NonZeroAgentExitCodeError", "policy": {"has_valid_reward": True}}
        native["step_results"][1]["exception_info"] = exception
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual(decision.execution_status, "incomplete")
        self.assertEqual(decision.phase_execution_status, "completed")
        self.assertEqual(decision.termination_reason, "NonZeroAgentExitCodeError")
        self.assertTrue(decision.grade_valid)
        self.assertEqual(decision.strict_reward, 0.5)

    def test_researchlab_known_top_level_agent_stop_with_only_phase_one_is_incomplete(self):
        native = self.researchlab(0.3, 1)
        native["step_results"].pop()
        native["exception_info"] = {"exception_type": "AgentTimeoutError", "policy": {"has_valid_reward": False}}
        native["reward_valid"] = False
        write(self.trial / "result.json", native)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual((decision.execution_status, decision.reason), ("incomplete", "required_phase_not_completed"))
        self.assertEqual(decision.phase_execution_status, "incomplete")
        self.assertEqual(decision.termination_reason, "AgentTimeoutError")
        self.assertFalse(decision.grade_valid)
        self.assertIsNone(decision.strict_reward)

    def test_reward_and_world_must_match_independent_final_receipt(self):
        self.researchlab(0.1, 0)
        self.assertEqual(self.reader.read(TRIAL_NAME, RESEARCHLAB).strict_reward, 0.0)
        path = self.trial / "steps" / PHASES[1] / "verifier/evaluation-receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["world_digest"] = "f" * 64
        write(path, receipt)
        decision = self.reader.read(TRIAL_NAME, RESEARCHLAB)
        self.assertEqual(decision.reason, "researchlab_evaluation_receipt_mismatch")
        self.assertIsNone(decision.strict_reward)

    def test_meridian_bound_receipt_accepts_only_matching_task_world_and_rubric(self):
        grade = self.meridian(bind_identity=True)
        self.assertEqual(self.reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).strict_reward, 0.25)
        receipt_path = self.trial / "verifier/evaluation.json"
        for key in ("task_id", "world_digest", "rubric_digest"):
            with self.subTest(key=key):
                write(receipt_path, grade | {key: "foreign"})
                self.assertEqual(self.reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "evaluation_receipt_identity_mismatch")
        grade.pop("rubric_digest")
        write(receipt_path, grade)
        self.assertEqual(self.reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "evaluation_receipt_identity_mismatch")

    def test_meridian_legacy_requires_matching_archived_runner_and_grader_bytes(self):
        grade = self.meridian(bind_identity=False)
        archived_reader = self.archived_meridian()
        self.assertEqual(self.reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "unbound_archived_meridian_receipt")
        self.assertEqual(archived_reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).strict_reward, 0.25)
        receipt = self.trial / "verifier/evaluation.json"
        write(receipt, grade | {"world_digest": "foreign"})
        self.assertEqual(archived_reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "evaluation_receipt_identity_mismatch")
        write(receipt, grade | {"unbound_extra": True})
        self.assertEqual(archived_reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "unbound_archived_meridian_receipt")
        write(receipt, grade)
        native_result = self.trial / "result.json"
        write(native_result, json.loads(native_result.read_bytes()) | {"finished_at": "later"})
        self.assertEqual(archived_reader.read(TRIAL_NAME, MERIDIAN_TASK_ID).reason, "unbound_archived_meridian_receipt")

    def test_meridian_emitter_rejects_conflicting_binding_and_malformed_digest(self):
        with self.assertRaises(ValueError):
            bind_meridian_verifier_receipt({}, world_digest="unbound", rubric_digest="b" * 64)
        with self.assertRaises(ValueError):
            bind_meridian_verifier_receipt({"task_id": "foreign"}, world_digest="a" * 64, rubric_digest="b" * 64)

    def test_factory_replaces_stock_reward_with_accepted_native_value(self):
        self.single_step()
        session = SimpleNamespace(
            result=SimpleNamespace(trial_name=TRIAL_NAME),
            verify=lambda transcript, final_state: FakeVerifyResult(env_reward=0.9, done=True),
            fetch_training_trace=lambda: "capture", wait_for_completion=lambda timeout_s: 0,
        )
        upstream = SimpleNamespace(model="old", create=lambda task, **kwargs: session,
                                   prompt_rows=lambda: [{"task_index": 0}])
        factory = ReceiptBackedOpenEnvFactory(self.reader, LEDGERFLOW, lambda **kwargs: upstream,
                                              indices=[0], sandbox="docker", reward_key="reward")
        self.assertEqual(factory.prompt_rows(), [{"task_index": 0}])
        factory.model = "new"
        self.assertEqual(upstream.model, "new")
        rollout = factory.create("prompt", seed=42, episode_id="episode")
        self.assertEqual(rollout.wait_for_completion(), 0)
        self.assertEqual(rollout.fetch_training_trace(), "capture")
        result = rollout.verify([])
        self.assertEqual(result.metrics, {"utility": 0.4, "safety": 0})
        self.assertEqual(result.artifacts, {
            "execution_status": "completed", "grade_valid": True, "termination_reason": None, "invalid_reason": None,
            "phase_execution_status": None,
        })
        self.assertEqual(strict_trl_reward(SimpleNamespace(env_reward=result.env_reward, tool_call_count=3)), 0.0)
        session.result = SimpleNamespace(trial_name="missing")
        self.assertIsNone(rollout.verify([]).env_reward)

    def test_factory_requires_one_index_and_no_implicit_backend_or_reward(self):
        for overrides in ({"indices": [0, 1]}, {"sandbox": "e2b"}, {"reward_key": "utility"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                options = {"indices": [0], "sandbox": "docker", "reward_key": "reward"} | overrides
                ReceiptBackedOpenEnvFactory(self.reader, LEDGERFLOW, lambda **kwargs: None, **options)


@dataclass
class FakeVerifyResult:
    env_reward: float | None
    done: bool
    metrics: dict = field(default_factory=dict)
    artifacts: dict = field(default_factory=dict)
