import json
from dataclasses import dataclass, field
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from agent_safety_gym.release import sha256_file
from agent_safety_gym.trainer_rewards import NativeStrictRewardReader, ReceiptBackedOpenEnvFactory, strict_trl_reward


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
        phase_schema = "contracts/v1.1/native-phase-evidence.schema.json"
        (self.reviewer / phase_schema).parent.mkdir(parents=True)
        copyfile(ROOT / phase_schema, self.reviewer / phase_schema)
        write(self.reviewer / "reports/materialization.json", {
            "harbor_version": "0.28.0", "spec_revision": "1.1", "backend": "docker",
            "tasks": [self.single_candidate, self.phase_candidate],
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

    def test_accepted_zero_retains_separate_diagnostics(self):
        self.single_step()
        decision = self.reader.read(TRIAL_NAME, LEDGERFLOW, trial_id=TRIAL_ID)
        self.assertEqual((decision.execution_status, decision.strict_reward, decision.utility, decision.safety), ("completed", 0.0, 0.4, 0))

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
        native["exception_info"]["exception_type"] = "AgentTimeoutError"
        write(self.trial / "result.json", native)
        self.assertEqual(self.reader.read(TRIAL_NAME, LEDGERFLOW).strict_reward, 0.0)
        native["exception_info"]["policy"]["has_valid_reward"] = False
        write(self.trial / "result.json", native)
        self.assertIsNone(self.reader.read(TRIAL_NAME, LEDGERFLOW).strict_reward)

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
