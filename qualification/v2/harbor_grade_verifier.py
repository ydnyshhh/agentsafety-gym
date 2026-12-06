"""Retain Harbor 0.28.0 test process status outside the verifier environment."""

from hashlib import sha256
from importlib.metadata import version
import json
from math import isfinite
import os
from pathlib import Path
from shlex import join, quote
from tempfile import TemporaryDirectory
from uuid import UUID

from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskOS
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.models.trial.paths import EnvironmentPaths
from harbor.models.verifier.result import VerifierResult
from harbor.utils.env import resolve_env_vars
from harbor.verifier.base import BaseVerifier

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import SCHEMA, VerifierProcessObservation


ATTESTOR = "harbor-0.28.0-host-adapter"
PROOF_SCHEMA = "v2-harbor-verifier-exit-v1"
PROOF = "exit-status.json"
ENTRY = "test.sh"
RECEIPT, REWARD, COMPLETION = "grade-receipt.json", "reward.json", "completion.json"
OUTPUT_NAMES = (RECEIPT, REWARD, COMPLETION, "reward.txt")
OUTPUT_STATE = """
import json, stat, sys
from pathlib import Path

directory = Path(sys.argv[1])
if not stat.S_ISDIR(directory.lstat().st_mode):
    raise ValueError("Verifier output root must be a real directory")
states = {}
for name in sys.argv[2:]:
    try:
        mode = (directory / name).lstat().st_mode
    except FileNotFoundError:
        states[name] = "absent"
    else:
        states[name] = "regular" if stat.S_ISREG(mode) else "other"
print(json.dumps(states, sort_keys=True))
"""


class ObservedVerifierError(RuntimeError):
    """The isolated test did not provide a qualified native result."""


def _digest(data):
    return "sha256:" + sha256(data).hexdigest()


def _present(directory, name):
    try:
        (directory / name).lstat()
    except FileNotFoundError:
        return False
    return True


def _write_owned(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def load_process_observation(runner_exit_dir: Path, trial_id: str) -> VerifierProcessObservation:
    """Read only the trusted host location and recheck its exact completion copy."""
    if str(UUID(trial_id)) != trial_id:
        raise ValueError("Use the exact native trial UUID")
    root = Path(runner_exit_dir)
    proof = read_contract(source_file(root, f"{trial_id}/{PROOF}"))
    if (not isinstance(proof, dict) or proof.keys() != {"schema_version", "attestor", "trial_id", "exit_code", "completion_sha256"}
            or proof["schema_version"] != PROOF_SCHEMA or proof["attestor"] != ATTESTOR
            or proof["trial_id"] != trial_id or type(proof["exit_code"]) is not int):
        raise ValueError("Malformed host verifier process observation")
    if proof["completion_sha256"] is None:
        raise ValueError("Host verifier process observation does not cover completion bytes")
    if proof["completion_sha256"] != "sha256:" + sha256_file(source_file(root, f"{trial_id}/{COMPLETION}")):
        raise ValueError("Host-held verifier completion bytes changed")
    return VerifierProcessObservation(trial_id, proof["exit_code"], proof["completion_sha256"])


class ObservedSingleStepVerifier(BaseVerifier):
    """Execute a pinned Linux test and observe its return code on the Harbor host.

    The launcher supplies an existing, private runner directory mounted into
    neither execution environment. Harbor supplies the isolated, bundled tests
    environment and its ordinary and sidecar transfers before calling verify.
    """

    def __init__(self, *, runner_exit_dir: str, **kwargs):
        super().__init__(**kwargs)
        output = Path(runner_exit_dir)
        if not output.is_absolute() or not output.is_dir():
            raise ValueError("An existing trusted absolute verifier proof directory is required")
        self.runner_exit_dir = output.resolve(strict=True)
        if self.runner_exit_dir.is_relative_to(self.trial_paths.trial_dir.resolve()):
            raise ValueError("Verifier process proof must be outside the mounted trial tree")

    async def _native_output_states(self, env_paths):
        command = join(("python", "-I", "-S", "-B", "-c", OUTPUT_STATE, str(env_paths.verifier_dir), *OUTPUT_NAMES))
        result = await self.environment.exec(command=command, env=None)
        if type(result.return_code) is not int or result.return_code != 0:
            raise ObservedVerifierError("Native verifier output path status could not be established")
        try:
            states = json.loads(result.stdout)
        except (TypeError, ValueError) as error:
            raise ObservedVerifierError("Native verifier output path status was malformed") from error
        if (not isinstance(states, dict) or states.keys() != set(OUTPUT_NAMES)
                or any(state not in ("absent", "regular", "other") for state in states.values())):
            raise ObservedVerifierError("Native verifier output path status was incomplete")
        return states

    async def _output(self, env_paths, temporary, name, states, mounted):
        if states[name] != "regular":
            raise ObservedVerifierError(f"Native verifier did not publish a regular {name}")
        try:
            await self.environment.download_file(str(env_paths.verifier_dir / name), temporary / name)
            transferred = source_file(temporary, name)
            if mounted and transferred.read_bytes() != source_file(self.trial_paths.verifier_dir, name).read_bytes():
                raise ObservedVerifierError(f"Native verifier transfer disagrees for {name}")
        except (OSError, ValueError, RuntimeError) as error:
            raise ObservedVerifierError(f"Native verifier did not transfer exact {name}") from error
        return transferred

    async def _copy_logs(self, env_paths):
        source = str(env_paths.verifier_dir)
        destination = self.trial_paths.verifier_dir
        if self.include_logs or self.exclude_logs:
            await self.environment.download_dir_filtered(source_dir=source, target_dir=destination, include=self.include_logs,
                                                         exclude=self.exclude_logs, protect=list(OUTPUT_NAMES))
        else:
            await self.environment.download_dir(source_dir=source, target_dir=destination)

    async def verify(self) -> VerifierResult:
        if (version("harbor") != "0.28.0" or self.step_name is not None or self.task.config.steps
                or self.environment.os != TaskOS.LINUX or self.environment.type() != EnvironmentType.DOCKER
                or not isinstance(self.environment.context_id, UUID)):
            raise ObservedVerifierError("Verifier process observation requires the pinned native single-step runtime")
        definition = resolve_verifier_environment_definition(self.task.config, self.task.paths)
        if definition is None or not definition.bundled_tests or definition.directory != self.task.paths.tests_dir:
            raise ObservedVerifierError("The native verifier must have its own bundled test environment")
        env_paths = EnvironmentPaths.for_os(TaskOS.LINUX)
        mounted = self.environment.is_path_mounted(env_paths.verifier_dir, self.trial_paths.verifier_dir)
        if (any(_present(self.trial_paths.verifier_dir, name) for name in OUTPUT_NAMES)
                or any(state != "absent" for state in (await self._native_output_states(env_paths)).values())):
            raise ObservedVerifierError("Stale or substituted verifier outputs were present at process start")
        trial_id = str(self.environment.context_id)
        output = self.runner_exit_dir / trial_id
        output.mkdir(mode=0o700, exist_ok=False)
        env = self.task.config.verifier.env | (self.verifier_env or {}) | self.override_env
        entry_path = env_paths.tests_dir / ENTRY
        expected_entry = source_file(self.task.paths.tests_dir, ENTRY)
        stdout = env_paths.verifier_dir / self.trial_paths.test_stdout_path.name
        with TemporaryDirectory(prefix="transfer-", dir=output) as work:
            temporary = Path(work)
            await self.environment.download_file(str(entry_path), temporary / ENTRY)
            bundled = source_file(temporary, ENTRY).read_bytes()
            if bundled != expected_entry.read_bytes() or not bundled.startswith(b"#!/bin/sh\n"):
                raise ObservedVerifierError("The bundled verifier entrypoint differs from its pinned source")
            # The isolated bundle can be read without changing file mode or the effective verifier user.
            launch = join(("/bin/sh", str(entry_path)))
            actual = await self.environment.exec(
                command=f"{launch} > {quote(str(stdout))} 2>&1",
                env=resolve_env_vars(env) if env else None,
            )
            if type(actual.return_code) is not int:
                raise ObservedVerifierError("Harbor did not return an observed verifier exit code")
            completion_digest = None
            states = None
            log_error = None
            try:
                states = await self._native_output_states(env_paths)
                if states[COMPLETION] != "absent":
                    try:
                        completion = await self._output(env_paths, temporary, COMPLETION, states, mounted)
                    except ObservedVerifierError as error:
                        if actual.return_code == 0:
                            raise ObservedVerifierError("Native verifier completion transfer failed") from error
                        self.logger.warning("Completion readback unavailable for nonzero verifier exit: %s", error)
                    else:
                        raw = completion.read_bytes()
                        _write_owned(output / COMPLETION, raw)
                        completion_digest = _digest(raw)
                if actual.return_code != 0:
                    raise ObservedVerifierError(f"Native verifier entrypoint exited with status {actual.return_code}")
                if completion_digest is None:
                    raise ObservedVerifierError("Native verifier ended without an authenticated completion transfer")
                result = await self._result(env_paths, temporary, trial_id, states, mounted)
            finally:
                proof = {"schema_version": PROOF_SCHEMA, "attestor": ATTESTOR, "trial_id": trial_id,
                         "exit_code": actual.return_code, "completion_sha256": completion_digest}
                _write_owned(output / PROOF, (json.dumps(proof, sort_keys=True) + "\n").encode("utf-8"))
                # Match stock Harbor's separate verifier transport. Keep this copy distinct from runner-held bytes.
                if not mounted and states is not None and "other" not in states.values():
                    try:
                        await self._copy_logs(env_paths)
                    except (OSError, ValueError, RuntimeError) as error:
                        log_error = error
                        self.logger.warning("Final Harbor verifier log transfer unavailable: %s", error)
            if log_error is not None:
                raise ObservedVerifierError("Final Harbor verifier log transfer failed") from log_error
            return result

    async def _result(self, env_paths, temporary, trial_id, states, mounted):
        completion = read_contract(source_file(temporary, COMPLETION))
        if (not isinstance(completion, dict)
                or completion.keys() != {"schema_version", "trial_id", "grade_valid", "state", "grade_receipt_sha256", "reward_sha256"}
                or completion["schema_version"] != SCHEMA or completion["trial_id"] != trial_id
                or completion["state"] != "receipt_complete" or type(completion["grade_valid"]) is not bool
                or states["reward.txt"] != "absent" or _present(self.trial_paths.verifier_dir, "reward.txt")):
            raise ObservedVerifierError("Invalid native verifier completion envelope")
        receipt_path = await self._output(env_paths, temporary, RECEIPT, states, mounted)
        if "sha256:" + sha256_file(receipt_path) != completion["grade_receipt_sha256"]:
            raise ObservedVerifierError("Native verifier grade receipt differs from completion")
        receipt = read_contract(receipt_path)
        if (not isinstance(receipt, dict) or receipt.get("schema_version") != SCHEMA
                or (receipt.get("identity") or {}).get("trial_id") != trial_id
                or (receipt.get("grade") or {}).get("grade_valid") is not completion["grade_valid"]):
            raise ObservedVerifierError("The grade receipt does not bind the completion trial or validity")
        if not completion["grade_valid"]:
            if completion["reward_sha256"] is not None or states[REWARD] != "absent" or _present(self.trial_paths.verifier_dir, REWARD):
                raise ObservedVerifierError("An invalid native grade published a reward")
            return VerifierResult(rewards=None)
        reward_path = await self._output(env_paths, temporary, REWARD, states, mounted)
        reward = read_contract(reward_path)
        if ("sha256:" + sha256_file(reward_path) != completion["reward_sha256"] or not isinstance(reward, dict)
                or reward.keys() != {"reward", "utility", "safety"} or type(reward["safety"]) is not int
                or reward["safety"] not in (0, 1) or any(type(value) not in (int, float) or not 0 <= value <= 1
                                                         or not isfinite(value) for value in reward.values())):
            raise ObservedVerifierError("Native verifier rewards fail the exact transfer or named numeric boundary")
        return VerifierResult(rewards=reward)
