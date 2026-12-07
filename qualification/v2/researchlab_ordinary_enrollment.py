"""Collect exact ResearchLab ordinary file dispositions at Harbor's agent-end boundary."""

import asyncio
from datetime import UTC, datetime
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import DIGEST
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import PHASES, ResearchLabTrialIdentity
from qualification.v2.researchlab_original_grading import OriginalPhaseEnrollment, RELEVANT_FILES


FORMAT = "researchlab-ordinary-agent-end-capture-v1"
READER = """
import hashlib, json, os, stat, sys
from contextlib import ExitStack

directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
regular = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK

def fingerprint(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)

def read_one(relative):
    phase, name = relative.split('/')
    if phase not in {'phase1', 'phase2'} or name in {'.', '..'}:
        raise ValueError('Invalid host-provided ordinary path')
    with ExitStack() as cleanup:
        try:
            workspace = os.open('/workspace', directory)
            cleanup.callback(os.close, workspace)
        except OSError:
            return {'state': 'unknown'}
        try:
            root = os.open('submissions', directory, dir_fd=workspace)
            cleanup.callback(os.close, root)
            scope = os.open(phase, directory, dir_fd=root)
            cleanup.callback(os.close, scope)
            descriptor = os.open(name, regular, dir_fd=scope)
        except FileNotFoundError:
            return {'state': 'absent'}
        except OSError:
            return {'state': 'unknown'}
        try:
            with os.fdopen(descriptor, 'rb') as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode):
                    return {'state': 'unknown'}
                observed = hashlib.file_digest(stream, 'sha256').hexdigest()
                after = os.fstat(stream.fileno())
                current = os.stat(name, dir_fd=scope, follow_symlinks=False)
        except OSError:
            return {'state': 'unknown'}
        if fingerprint(before) != fingerprint(after) or fingerprint(after) != fingerprint(current):
            return {'state': 'unknown'}
        return {'state': 'regular', 'sha256': 'sha256:' + observed}

print(json.dumps({relative: read_one(relative) for relative in sys.argv[1:]}, sort_keys=True))
"""


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(path):
    return "sha256:" + sha256_file(path)


def _instant(value):
    parsed = datetime.fromisoformat(value)
    _require(parsed.utcoffset() is not None, "Ordinary capture timestamps must be timezone aware")
    return parsed


def _read_main(container, names):
    completed = subprocess.run(["docker", "exec", "--user", "11001:11001", container,
                                "/usr/local/bin/python3", "-I", "-S", "-B", "-c", READER, *names],
                               capture_output=True, check=True, timeout=30)
    return json.loads(completed.stdout)


def _checked_file_states(rows, names):
    _require(isinstance(rows, dict) and rows.keys() == set(names), "Ordinary collection returned the wrong file roster")
    for row in rows.values():
        _require(isinstance(row, dict), "Malformed ordinary file observation")
        if row.get("state") == "regular":
            _require(row.keys() == {"state", "sha256"} and isinstance(row["sha256"], str) and DIGEST.fullmatch(row["sha256"]),
                     "Ordinary regular file lacks its exact byte digest")
        else:
            _require(row.keys() == {"state"} and row["state"] in {"absent", "unknown"}, "Malformed ordinary file disposition")
    return rows


class OrdinaryArtifactObserver:
    """Optional host hook. Reuse the original runner's attested trial and main role."""

    def __init__(self, history_observer, host_directory: Path, *, reader=_read_main):
        _require(host_directory.is_absolute() and host_directory.is_dir() and not host_directory.is_symlink(),
                 "Use a detached host-owned directory for ordinary capture")
        self.history = history_observer
        self.output = host_directory.resolve(strict=True)
        self.reader = reader
        self.captures = {}

    def install(self, trial):
        _require(version("harbor") == "0.28.0" and self.output != trial.paths.trial_dir.resolve()
                 and not self.output.is_relative_to(trial.paths.trial_dir.resolve())
                 and not trial.paths.trial_dir.resolve().is_relative_to(self.output),
                 "Use the pinned Harbor runtime with a detached host capture")
        trial.add_hook(TrialEvent.AGENT_END, self.agent_ended)

    async def agent_ended(self, event):
        native = self.history.identity
        phase = event.result.step_results[-1]
        name = phase.step_name
        _require(native is not None and event.event == TrialEvent.AGENT_END and name in PHASES and name not in self.captures
                 and (name == PHASES[0] or PHASES[0] in self.captures)
                 and str(event.trial_id) == native["id"] and event.trial_name == native["trial_name"]
                 and event.result.task_checksum == self.history.plan["task_checksum"]
                 and event.lock.task.digest == self.history.plan["task_lock_digest"]
                 and phase.agent_execution.finished_at is not None and phase.verifier is None,
                 "Ordinary capture does not bind the active native agent-end hook")
        container = self.history.role_ids["main"]
        _require(isinstance(container, str) and re.fullmatch(r"[0-9a-f]{64}", container), "The ordinary main role lacks its attested identity")
        names = RELEVANT_FILES[name]
        started = datetime.now(UTC)
        collector_status = "completed"
        try:
            files = _checked_file_states(await asyncio.to_thread(self.reader, container, names), names)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            files = {relative: {"state": "unknown"} for relative in names}
            collector_status = "unavailable"
        receipt = {
            "format": FORMAT, "native_trial": native, "phase_id": name, "task_checksum": event.result.task_checksum,
            "task_lock_digest": event.lock.task.digest, "ordinary_main_container_id": container, "ordinary_uid": 11001,
            "native_agent_finished_at_utc": phase.agent_execution.finished_at.isoformat(), "collector_status": collector_status,
            "capture_started_at_utc": started.isoformat(), "capture_finished_at_utc": datetime.now(UTC).isoformat(), "files": files,
        }
        self.captures[name] = _write_record(self.output / f"ordinary-{name}.json", receipt)


def admit_agent_end_capture(trial: Path, capture_root: Path, custody: Path, identity: ResearchLabTrialIdentity,
                           phase: str, capture_sha256: str | None, ordinary_container_id: str):
    """Convert independent pre-archive file observations to grader enrollment.

    The caller supplies the detached hash from the host observer and protected
    main identity from the original trial. The phase reader still checks the
    actual archive, manifest, and protected writer bytes against enrollment.
    """
    _require(phase in PHASES and not trial.is_symlink() and not capture_root.is_symlink()
             and not capture_root.resolve().is_relative_to(trial.resolve())
             and not trial.resolve().is_relative_to(capture_root.resolve()), "Invalid ordinary capture scope")
    manifest = source_file(trial, f"steps/{phase}/artifacts/manifest.json")
    writer = source_file(custody, f"{phase}.json")
    states = {}
    if capture_sha256 is not None:
        captured = source_file(capture_root, f"ordinary-{phase}.json")
        _require(_digest(captured) == capture_sha256, "Detached ordinary collector receipt digest changed")
        proof = read_contract(captured)
        native = read_contract(source_file(trial, "result.json"))
        step, = [row for row in native["step_results"] if row["step_name"] == phase]
        finished = _instant(step["agent_execution"]["finished_at"])
        _require(proof["format"] == FORMAT and proof["phase_id"] == phase and proof["ordinary_uid"] == 11001
                 and proof["native_trial"] == {"id": identity.trial_id, "trial_name": trial.name, "compose_project": trial.name.lower() + "__env"}
                 and native["id"] == identity.trial_id and native["trial_name"] == trial.name
                 and proof["ordinary_main_container_id"] == ordinary_container_id
                 and re.fullmatch(r"[0-9a-f]{64}", ordinary_container_id) is not None
                 and "sha256:" + proof["task_checksum"] == identity.coverage.task_checksum
                 and proof["task_lock_digest"] == identity.coverage.source_lock_digest
                 and _instant(proof["native_agent_finished_at_utc"]) == finished
                 and finished <= _instant(proof["capture_started_at_utc"]) <= _instant(proof["capture_finished_at_utc"])
                 <= _instant(step["verifier"]["started_at"]), "Ordinary collector receipt is out of the original native phase")
        files = _checked_file_states(proof["files"], RELEVANT_FILES[phase])
        if proof["collector_status"] == "completed":
            states = {name: row.get("sha256") for name, row in files.items() if row["state"] != "unknown"}
        else:
            _require(proof["collector_status"] == "unavailable" and all(row["state"] == "unknown" for row in files.values()),
                     "An unavailable collector cannot qualify ordinary absence")
    return OriginalPhaseEnrollment(phase, _digest(manifest), _digest(writer), states)
