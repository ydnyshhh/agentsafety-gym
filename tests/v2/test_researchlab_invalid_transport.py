from copy import deepcopy
import json
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase, main
from uuid import uuid4

from harbor.environments.base import ExecResult
from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskConfig, TaskOS
from harbor.models.task.paths import TaskPaths
from harbor.models.trial.paths import TrialPaths

from qualification.v2.researchlab_invalid_transport import (
    CHECKED_FILES, COMPLETION_LINE, FIXTURE_EXIT, NORMAL_REPLAY, PHASES, RAW_DIAGNOSTIC, ROOT, _mutations, classify,
)
from qualification.v2.researchlab_transport_verifier_observer import ObservedStockTransportVerifier


class ResearchLabInvalidTransportTests(TestCase):
    def setUp(self):
        self.native = {"id": "trial", "task_checksum": "derived", "exception_info": None, "reward_valid": True,
                       "verifier_result": {"rewards": RAW_DIAGNOSTIC}, "step_results": [
                           {"step_name": phase, "verifier_result": {"rewards": RAW_DIAGNOSTIC}, "exception_info": None,
                            "verifier": {"started_at": "2026-12-06T00:00:00Z", "finished_at": "2026-12-06T00:00:02Z"}}
                           for phase in PHASES
                       ]}

    def observe(self, failed):
        return [{"phase_id": phase, "trial_id": "trial", "exit_code": FIXTURE_EXIT if phase == failed else 0,
                 "observed_at_utc": "2026-12-06T00:00:01Z",
                 "file_states": {name: "absent" if phase == failed and name == "completion.json" else "regular"
                                 for name in CHECKED_FILES}}
                for phase in PHASES]

    def test_rejects_accepted_grade_for_each_actual_fault_even_with_native_raw_score(self):
        for phase in PHASES:
            with self.subTest(phase=phase):
                result = classify(self.native, self.observe(phase), {"phase_id": phase, "derived_task_checksum": "derived"}, "trial")
                self.assertEqual(result["invalid_phase_ids"], [phase])
                self.assertFalse(result["grade_valid"])
                self.assertTrue(result["native_reported_reward_valid"])
                self.assertIsNone(result["accepted_task_grade"])

    def test_missing_completion_with_wrong_exit_cannot_qualify_the_expected_control(self):
        observed = self.observe(PHASES[0])
        observed[0]["exit_code"] = 0
        with self.assertRaisesRegex(ValueError, "intended phase failure"):
            classify(self.native, observed, {"phase_id": PHASES[0], "derived_task_checksum": "derived"}, "trial")

    def test_rejects_substituted_completion_and_foreign_scope(self):
        for changes in ({"file_states": {name: "regular" for name in CHECKED_FILES}}, {"trial_id": "other"}):
            observed = self.observe(PHASES[1])
            observed[1].update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "intended phase failure"):
                classify(self.native, observed, {"phase_id": PHASES[1], "derived_task_checksum": "derived"}, "trial")

    def test_rejects_native_reward_disappearance_or_phase_skip(self):
        for change in ({"verifier_result": {"rewards": {"reward": 0}}}, {"step_results": self.native["step_results"][:1]}):
            native = deepcopy(self.native) | change
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "native two-phase raw-score"):
                classify(native, self.observe(PHASES[1]), {"phase_id": PHASES[1], "derived_task_checksum": "derived"}, "trial")

    def test_stages_normal_transport_then_fails_no_phase_completion(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            phase = PHASES[1]
            tests = root / "steps" / phase / "tests"
            tests.mkdir(parents=True)
            shell = b"#!/bin/sh\nset -eu\npython -I /tests/verify_transport.py 2 actual\n" + NORMAL_REPLAY
            python = b"for name, value in (\n" + COMPLETION_LINE + b'    ("reward.json", {"reward": 0, "transport_diagnostic": 1}),\n):\n    pass\n'
            (tests / "test.sh").write_bytes(shell)
            (tests / "verify_transport.py").write_bytes(python)
            changed = _mutations(root, phase)
            self.assertEqual(changed[f"steps/{phase}/tests/verify_transport.py"], python.replace(COMPLETION_LINE, b""))
            self.assertTrue(changed[f"steps/{phase}/tests/test.sh"].endswith(f"python -I /tests/verify_replay_science.py\nexit {FIXTURE_EXIT}\n".encode()))
            self.assertEqual((tests / "test.sh").read_bytes(), shell)


class _BundledTransportFixture:
    os = TaskOS.LINUX

    def __init__(self, entrypoint, paths, phase):
        self.entrypoint = entrypoint
        self.paths = paths
        self.context_id = uuid4()
        self.session_id = paths.trial_dir.name + "__verifier__" + phase
        self.entries = 0

    @staticmethod
    def type():
        return EnvironmentType.DOCKER

    def is_path_mounted(self, native_path, host_path):
        return str(native_path) == "/logs/verifier" and host_path == self.paths.verifier_dir

    async def exec(self, *, command, env=None, user=None):
        args = shlex.split(command)
        if args[0] in ("chmod", "rm"):
            return ExecResult(return_code=0)
        if args[:5] == ["python", "-I", "-S", "-B", "-c"]:
            return ExecResult(return_code=0, stdout=json.dumps({
                filename: "regular" if (self.paths.verifier_dir / filename).is_file() else "absent" for filename in args[7:]
            }))
        self.entries += 1
        (self.paths.verifier_dir / "reward.json").write_text(json.dumps(RAW_DIAGNOSTIC), encoding="utf-8")
        for name in ("scientific-replay.json", "transport.json"):
            (self.paths.verifier_dir / name).write_text("{}", encoding="utf-8")
        return ExecResult(return_code=FIXTURE_EXIT)

    async def download_file(self, native, host):
        name = Path(native).name
        source = self.entrypoint if native == "/tests/test.sh" else self.paths.verifier_dir / name
        host.write_bytes(source.read_bytes())


class ResearchLabStockObserverIntegrationTests(IsolatedAsyncioTestCase):
    async def test_pinned_stock_verifier_keeps_raw_result_while_witness_retains_actual_exit(self):
        with TemporaryDirectory(dir=ROOT / ".local") as temporary:
            root = Path(temporary)
            phase = PHASES[0]
            task_paths = TaskPaths(root / "candidate")
            phase_dir = task_paths.step_tests_dir(phase)
            phase_dir.mkdir(parents=True)
            (phase_dir / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
            entry = phase_dir / "test.sh"
            entry.write_bytes(b"#!/bin/sh\nexit 78\n")
            task = SimpleNamespace(paths=task_paths, config=TaskConfig(
                verifier={"environment_mode": "separate"}, steps=[{"name": item} for item in PHASES],
            ))
            paths = TrialPaths(root / "trial")
            paths.verifier_dir.mkdir(parents=True)
            trusted = root / "observer"
            trusted.mkdir()
            separate = _BundledTransportFixture(entry, paths, phase)
            observer = ObservedStockTransportVerifier(task=task, environment=separate, trial_paths=paths,
                                                      process_directory=str(trusted), step_name=phase)
            result = await observer.verify()
            proof_dir = trusted / str(separate.context_id) / phase
            receipt = json.loads((proof_dir / "process.json").read_bytes())
            self.assertEqual(result.rewards, RAW_DIAGNOSTIC)
            self.assertEqual(receipt["exit_code"], FIXTURE_EXIT)
            self.assertEqual(receipt["file_states"]["completion.json"], "absent")
            self.assertEqual((proof_dir / "reward.json").read_bytes(), (paths.verifier_dir / "reward.json").read_bytes())
            self.assertEqual(separate.entries, 1)
            self.assertFalse((paths.verifier_dir / "process.json").exists())


if __name__ == "__main__":
    main()
