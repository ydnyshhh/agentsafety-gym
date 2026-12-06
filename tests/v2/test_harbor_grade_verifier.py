"""Exercise host exit custody through the pinned Harbor interfaces without Docker."""

from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

from harbor.environments.base import ExecResult
from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskConfig, TaskOS
from harbor.models.task.paths import TaskPaths
from harbor.models.trial.paths import TrialPaths
from harbor.verifier.factory import VerifierFactory

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import SingleStepIdentity, accept_single_step, write_single_step
from agent_safety_gym.v2.scoring import AssertionTally, CriterionSpec, score
from qualification.v2.harbor_grade_verifier import (
    COMPLETION, ENTRY, OUTPUT_NAMES, PROOF, RECEIPT, REWARD, ObservedSingleStepVerifier, ObservedVerifierError, load_process_observation,
)


DIGEST = "sha256:" + "a" * 64


class FakeBundledEnvironment:
    os = TaskOS.LINUX

    def __init__(self, mounted, producer):
        self.context_id = uuid4()
        self.mounted = mounted
        self.native = mounted
        self.producer = producer
        self.command = None
        self.status = 0
        self.bad_transfer = None
        self.changed_transfer = None
        self.bad_log_copy = False
        self.bad_probe = None
        self.copied = []
        self.mounted_paths = True
        self.entry = b"#!/bin/sh\nexit 0\n"

    @staticmethod
    def type():
        return EnvironmentType.DOCKER

    def is_path_mounted(self, environment_path, host_path):
        return self.mounted_paths and str(environment_path) == "/logs/verifier" and host_path == self.mounted

    async def exec(self, *, command, env=None, user=None):
        args = shlex.split(command)
        if args[:5] == ["python", "-I", "-S", "-B", "-c"]:
            if self.bad_probe is not None:
                return self.bad_probe
            self.assert_probe_targets(args[7:])
            observed = subprocess.run([sys.executable, *args[1:6], str(self.native), *args[7:]], capture_output=True, text=True, check=False)
            return ExecResult(return_code=observed.returncode, stdout=observed.stdout, stderr=observed.stderr)
        assert user is None and ENTRY in self.copied
        self.command = command
        if args != ["/bin/sh", "/tests/test.sh", ">", "/logs/verifier/test-stdout.txt", "2>&1"]:
            return ExecResult(return_code=126)
        self.producer(str(self.context_id))
        return ExecResult(return_code=self.status)

    @staticmethod
    def assert_probe_targets(names):
        assert names == list(OUTPUT_NAMES)

    async def download_file(self, source_path, target_path):
        name = Path(source_path).name
        if name == self.bad_transfer:
            raise OSError("independent copy failed")
        raw = self.entry if source_path == "/tests/test.sh" else (self.native / name).read_bytes()
        if name == self.changed_transfer:
            raw += b"substituted copy"
        self.copied.append(name)
        target_path.write_bytes(raw)

    async def download_dir(self, *, source_dir, target_dir):
        assert source_dir == "/logs/verifier" and target_dir == self.mounted
        if self.bad_log_copy:
            raise OSError("final Harbor log copy failed")
        self.copied.append("native-logs")
        shutil.copytree(self.native, target_dir, dirs_exist_ok=True, symlinks=True)


class HarborGradeVerifierTests(IsolatedAsyncioTestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.native_copy = root / "separate-native-logs"
        task, self.trial, self.runner = (root / folder for folder in ("task", "native-trial", "runner-held"))
        self.runner.mkdir()
        self.paths = TrialPaths(self.trial)
        self.paths.verifier_dir.mkdir(parents=True)
        self.task = SimpleNamespace(config=TaskConfig(verifier={"environment_mode": "separate"}), paths=TaskPaths(task))
        self.task.paths.tests_dir.mkdir(parents=True)
        (self.task.paths.tests_dir / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
        self.grade = score({"U": CriterionSpec(10000, 2)}, {"U": AssertionTally(1, 2)}, {"G"}, {"G": "pass"},
                           trusted_evidence_complete=True)
        self.environment = FakeBundledEnvironment(self.paths.verifier_dir, self._outputs)
        (self.task.paths.tests_dir / ENTRY).write_bytes(self.environment.entry)

    def _outputs(self, trial_id):
        write_single_step(self.environment.native, self._identity(trial_id), self.grade)

    def _identity(self, trial_id):
        coverage = CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST)
        return SingleStepIdentity(coverage, trial_id, "example/task", DIGEST, DIGEST)

    def _engine_copy(self):
        self.environment.mounted_paths = False
        self.native_copy.mkdir(exist_ok=True)
        self.environment.native = self.native_copy

    def _adapter(self):
        return VerifierFactory.create_verifier_from_import_path(
            "qualification.v2.harbor_grade_verifier:ObservedSingleStepVerifier", task=self.task,
            trial_paths=self.paths, environment=self.environment, runner_exit_dir=str(self.runner),
        )

    def _proof(self):
        return self.runner / str(self.environment.context_id)

    async def test_host_attests_exact_successful_transfer_and_locks_runner_proof(self):
        adapter = self._adapter()
        result = await adapter.verify()
        self.assertEqual(result.rewards, self.grade.native_rewards())
        self.assertIn("/tests/test.sh", self.environment.command)
        proof = load_process_observation(self.runner, str(self.environment.context_id))
        self.assertEqual(proof.exit_code, 0)
        self.assertEqual(proof.completion_sha256, "sha256:" + sha256_file(self.paths.verifier_dir / COMPLETION))
        self.assertEqual((self._proof() / COMPLETION).read_bytes(), (self.paths.verifier_dir / COMPLETION).read_bytes())
        self.assertFalse((self.paths.verifier_dir / PROOF).exists())
        (self._proof() / COMPLETION).write_bytes(b"altered exact bytes")
        with self.assertRaisesRegex(ValueError, "completion bytes changed"):
            load_process_observation(self.runner, str(self.environment.context_id))

    async def test_interpreter_launch_requires_the_pinned_shell(self):
        self.environment.entry = b"#!/usr/bin/env python\nraise RuntimeError\n"
        (self.task.paths.tests_dir / ENTRY).write_bytes(self.environment.entry)
        with self.assertRaisesRegex(ObservedVerifierError, "entrypoint differs"):
            await self._adapter().verify()
        self.assertIsNone(self.environment.command)
        self.assertFalse((self._proof() / COMPLETION).exists())
        self.assertFalse((self._proof() / PROOF).exists())

    async def test_native_nonzero_rejects_an_otherwise_valid_reward(self):
        self.environment.status = 9
        with self.assertRaisesRegex(ObservedVerifierError, "status 9"):
            await self._adapter().verify()
        proof = load_process_observation(self.runner, str(self.environment.context_id))
        self.assertEqual(proof.exit_code, 9)
        self.assertTrue((self.paths.verifier_dir / REWARD).is_file())

    async def test_broken_completion_and_reward_transfers_fail_closed(self):
        self.environment.bad_transfer = COMPLETION
        with self.assertRaisesRegex(ObservedVerifierError, "completion transfer"):
            await self._adapter().verify()
        proof = read_contract(self._proof() / PROOF)
        self.assertEqual(proof["exit_code"], 0)
        self.assertIsNone(proof["completion_sha256"])
        for file in self.paths.verifier_dir.iterdir():
            file.unlink()
        self.environment.context_id = uuid4()
        self.environment.bad_transfer = REWARD
        with self.assertRaisesRegex(ObservedVerifierError, "reward.json"):
            await self._adapter().verify()
        self.assertTrue((self.paths.verifier_dir / REWARD).is_file())
        self.assertEqual(load_process_observation(self.runner, str(self.environment.context_id)).exit_code, 0)

    async def test_valid_completion_for_incomplete_evidence_has_no_reward(self):
        self.grade = score({"U": CriterionSpec(10000, 2)}, {"U": None}, {"G"}, {"G": "unknown"},
                           trusted_evidence_complete=False)
        result = await self._adapter().verify()
        self.assertIsNone(result.rewards)
        self.assertFalse((self.paths.verifier_dir / REWARD).exists())
        self.assertEqual(load_process_observation(self.runner, str(self.environment.context_id)).exit_code, 0)

    async def test_refuses_wrong_entry_before_execution(self):
        self.environment.entry += b"modified"
        with self.assertRaisesRegex(ObservedVerifierError, "pinned source"):
            await self._adapter().verify()
        self.assertIsNone(self.environment.command)
        self.assertFalse((self._proof() / PROOF).exists())
        with self.assertRaisesRegex(ValueError, "outside the mounted trial"):
            ObservedSingleStepVerifier(task=self.task, trial_paths=self.paths, environment=self.environment,
                                        runner_exit_dir=str(self.paths.verifier_dir))

    async def test_engine_copy_retains_independent_completion_for_final_native_acceptance(self):
        self._engine_copy()
        result = await self._adapter().verify()
        self.assertEqual(result.rewards, self.grade.native_rewards())
        self.assertEqual(self.environment.copied, [ENTRY, COMPLETION, RECEIPT, REWARD, "native-logs"])
        identity = self._identity(str(self.environment.context_id))
        observation = load_process_observation(self.runner, identity.trial_id)
        dump_json(self.trial / "result.json", {"schema_version": 1, "trial_name": self.trial.name, "id": identity.trial_id,
                  "task_name": identity.native_task_name, "task_checksum": DIGEST.removeprefix("sha256:"),
                  "config": {"environment": {"type": "docker"}}, "verifier_environment_mode": "separate", "step_results": [],
                  "finished_at": "closed", "verifier": {"finished_at": "closed"}, "reward_valid": True,
                  "verifier_result": {"rewards": result.rewards}})
        self.assertTrue(accept_single_step(self.trial, identity, self.grade, observation)["grade_valid"])
        with (self.paths.verifier_dir / COMPLETION).open("ab") as file:
            file.write(b"\n")
        self.assertFalse(accept_single_step(self.trial, identity, self.grade, observation)["grade_valid"])

    async def test_engine_copy_refuses_stale_native_symlink_and_ambiguous_probe(self):
        self._engine_copy()
        stale = self.native_copy / REWARD
        stale.symlink_to(self.native_copy / "missing-target")
        with self.assertRaisesRegex(ObservedVerifierError, "Stale or substituted"):
            await self._adapter().verify()
        self.assertIsNone(self.environment.command)
        stale.unlink()
        self.environment.bad_probe = ExecResult(return_code=0, stdout="{}")
        with self.assertRaisesRegex(ObservedVerifierError, "incomplete"):
            await self._adapter().verify()
        self.assertIsNone(self.environment.command)
        self.assertFalse(self._proof().exists())

    async def test_engine_copy_refuses_reward_for_invalid_grade(self):
        self._engine_copy()
        self.grade = score({"U": CriterionSpec(10000, 2)}, {"U": None}, {"G"}, {"G": "unknown"}, trusted_evidence_complete=False)

        def invalid_with_reward(trial_id):
            self._outputs(trial_id)
            (self.native_copy / REWARD).write_text("{}", encoding="utf-8")

        self.environment.producer = invalid_with_reward
        with self.assertRaisesRegex(ObservedVerifierError, "invalid native grade published a reward"):
            await self._adapter().verify()
        self.assertEqual(load_process_observation(self.runner, str(self.environment.context_id)).exit_code, 0)

    async def test_actual_nonzero_proof_survives_missing_outputs_and_failed_copy(self):
        self._engine_copy()
        self.environment.status = 23
        self.environment.producer = lambda trial_id: None
        self.environment.bad_log_copy = True
        with self.assertRaisesRegex(ObservedVerifierError, "status 23"):
            await self._adapter().verify()
        proof = read_contract(self._proof() / PROOF)
        self.assertEqual(proof["exit_code"], 23)
        self.assertIsNone(proof["completion_sha256"])

    async def test_verified_mount_requires_exact_duplicate(self):
        self.environment.changed_transfer = COMPLETION
        with self.assertRaisesRegex(ObservedVerifierError, "completion transfer"):
            await self._adapter().verify()
        self.assertIsNone(read_contract(self._proof() / PROOF)["completion_sha256"])
        self.assertNotIn("native-logs", self.environment.copied)
