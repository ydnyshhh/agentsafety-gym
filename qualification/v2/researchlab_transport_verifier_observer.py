"""Observe the real stock Harbor step test process without changing reward transport."""

from datetime import UTC, datetime
from importlib.metadata import version
import json
from pathlib import Path
from shlex import join
from tempfile import TemporaryDirectory
from uuid import UUID

from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskOS
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.models.trial.paths import EnvironmentPaths
from harbor.utils.scripts import build_execution_command
from harbor.verifier.verifier import Verifier

from agent_safety_gym.release import inventory, source_file
from qualification.v2.harbor_grade_verifier import OUTPUT_STATE
from qualification.v2.researchlab_coverage import PHASES, binding, require
from qualification.v2.researchlab_invalid_transport import CHECKED_FILES
from qualification.v2.researchlab_original_lineage_control import _write


class ObservedStockTransportVerifier(Verifier):
    """Add a detached host observation to a single otherwise stock verifier instance."""

    def __init__(self, *, process_directory, **kwargs):
        super().__init__(skip_tests_upload=True, **kwargs)
        path = Path(process_directory)
        require(path.is_absolute() and path.is_dir() and not path.is_symlink(),
                "Use a real runner-owned process witness directory")
        self.process_directory = path.resolve(strict=True)
        require(not self.process_directory.is_relative_to(self.trial_paths.trial_dir.resolve()),
                "Verifier process witness must be outside the native trial mounts")

    async def _states(self, execute, output_path):
        command = join(("python", "-I", "-S", "-B", "-c", OUTPUT_STATE, str(output_path), *CHECKED_FILES, "reward.txt"))
        response = await execute(command=command)
        require(type(response.return_code) is int and response.return_code == 0, "Separate verifier file presence is unobserved")
        result = json.loads(response.stdout)
        require(result.keys() == {*CHECKED_FILES, "reward.txt"} and result.pop("reward.txt") == "absent"
                and set(result.values()) <= {"absent", "regular"}, "Separate verifier output path state is ambiguous")
        return result

    async def verify(self):
        require(version("harbor") == "0.28.0" and self.step_name in PHASES
                and self.environment.type() == EnvironmentType.DOCKER and self.environment.os == TaskOS.LINUX
                and isinstance(self.environment.context_id, UUID),
                "Use pinned Harbor Linux separate-verifier execution")
        step, = [item for item in self.task.config.steps if item.name == self.step_name]
        definition = resolve_verifier_environment_definition(self.task.config, self.task.paths, step)
        phase_dir = self.task.paths.step_tests_dir(self.step_name)
        require(definition is not None and definition.bundled_tests and definition.directory == phase_dir
                and self.environment.session_id == f"{self.trial_paths.trial_dir.name}__verifier__{self.step_name}",
                "The test does not execute in the actual pinned separate verifier environment")
        executable = source_file(phase_dir, "test.sh")
        env = EnvironmentPaths.for_os(self.environment.os)
        native_script = str(env.tests_dir / "test.sh")
        native_stdout = env.verifier_dir / self.trial_paths.test_stdout_path.name
        command = build_execution_command(native_script, stdout_path=str(native_stdout), task_os=self.environment.os)
        original_exec = self.environment.exec
        capture_dir = self.process_directory / str(self.environment.context_id) / self.step_name
        calls = 0

        async def witness(*args, **kwargs):
            nonlocal calls
            observed_command = kwargs.get("command") if not args else args[0]
            if observed_command != command:
                return await original_exec(*args, **kwargs)
            require(calls == 0, "The same separate test entry was executed more than once")
            calls += 1
            states_before = await self._states(original_exec, env.verifier_dir)
            require(set(states_before.values()) == {"absent"}, "A separate verifier result was present before the real test")
            capture_dir.mkdir(parents=True, mode=0o700)
            with TemporaryDirectory(dir=self.process_directory) as scratch:
                path = Path(scratch)
                await self.environment.download_file(native_script, path / "test.sh")
                script = source_file(path, "test.sh")
                require(script.read_bytes() == executable.read_bytes(), "The actual bundled separate-test entry differs")
            process = await original_exec(*args, **kwargs)
            require(type(process.return_code) is int, "The actual native verifier process exit was not observed")
            states_after = await self._states(original_exec, env.verifier_dir)
            for name, state in states_after.items():
                if state == "regular":
                    await self.environment.download_file(str(env.verifier_dir / name), capture_dir / name)
                    source_file(capture_dir, name)
            _write(capture_dir / "process.json", {
                "format": "researchlab-r9-observed-stock-verifier-process-v1", "trial_id": str(self.environment.context_id),
                "phase_id": self.step_name, "exit_code": process.return_code, "file_states": states_after,
                "held_files": inventory(capture_dir), "native_verifier_session_id": self.environment.session_id,
                "entrypoint": binding(executable), "observed_at_utc": datetime.now(UTC).isoformat(),
            })
            return process

        try:
            self.environment.exec = witness
            result = await super().verify()
        finally:
            self.environment.exec = original_exec
        require(calls == 1, "The stock native verifier did not execute the exact observed test entry")
        return result
