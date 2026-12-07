"""Enroll detached evaluator evidence into the bundled Harbor step verifier."""

from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from shlex import join
from tempfile import TemporaryDirectory
from uuid import UUID

import harbor
from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskOS
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import (
    EARLY, ENROLLED_OBSERVER, EVALUATOR_DELIVERY, EVALUATOR_INPUT, PHASES, ResearchLabPhaseEvidence, ResearchLabTrialIdentity,
    _enrolled_delivery,
)
from qualification.v2.researchlab_original_grading import NOTICE, NOTICE_SOURCE, _declared_transfer
from qualification.v2.researchlab_transport_verifier_observer import ObservedStockTransportVerifier


IMPORT_PATH = ENROLLED_OBSERVER
FORMAT = "researchlab-evaluator-phase-input-v1"
INPUT = EVALUATOR_INPUT
DELIVERY = EVALUATOR_DELIVERY
REMOTE = "/tests/private/" + INPUT
MAX_INPUT = 32 * 1024 * 1024
FILES = ("trial/trial.py", "verifier/factory.py", "verifier/verifier.py", "verifier/base.py", "environments/docker/docker.py",
         "environments/docker/docker_unix.py", "models/task/verifier_mode.py", "utils/scripts.py")
CHECK_DESTINATION = """
import stat, sys
from pathlib import Path
target = Path(sys.argv[1])
for parent in target.parents:
    if not stat.S_ISDIR(parent.lstat().st_mode):
        raise ValueError("The evaluator-only destination is not its expected directory")
try:
    target.lstat()
except FileNotFoundError:
    pass
else:
    raise ValueError("The evaluator-only destination was already populated")
"""


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _digest(path):
    return "sha256:" + sha256_file(path)


def _private(path, trial):
    path, trial = Path(path), Path(trial).resolve()
    _require(path.is_absolute() and path.is_dir() and not path.is_symlink()
             and not path.resolve().is_relative_to(trial) and not trial.is_relative_to(path.resolve()),
             "Use a detached host-owned evaluator input directory")
    return path.resolve()


def harbor_intake_pins():
    """Return the installed interface files for detached launch pinning."""
    root = Path(harbor.__file__).resolve().parent
    _require(version("harbor") == "0.28.0", "The evaluator intake requires pinned Harbor 0.28.0")
    return {name: _digest(source_file(root, name)) for name in FILES}


def _phase_inputs(trial, phase, identity, evidence, process_root):
    _require(phase in PHASES and evidence["phase_id"] == phase, "The evaluator phase ordinal changed")
    stage = trial / "steps" / phase
    seal_path = f"artifacts/evidence/{phase}.json"
    archived_seal = source_file(stage, seal_path)
    transfers = read_contract(source_file(stage, "artifacts/manifest.json"))
    seal = read_contract(archived_seal)
    _require(_declared_transfer(transfers, f"/vault/{phase}.json", seal_path, "state-evidence", "ok")
             and seal["phase_id"] == phase and seal["candidate_digest"] == identity["candidate_digest"]
             and _digest(archived_seal) == evidence["protected_seal_digest"],
             "The evaluator input binds a different protected phase transfer")
    previous = evidence["previous_completion_digest"]
    if phase == EARLY:
        notice = stage / NOTICE
        _require(previous is None and seal["previous_seal_digest"] is None and seal["triggered_notice_digest"] is None
                 and not notice.exists() and not notice.is_symlink(), "The preliminary input cannot include later evidence")
    else:
        notice = source_file(stage, NOTICE)
        prior_seal = source_file(trial, f"steps/{EARLY}/artifacts/evidence/{EARLY}.json")
        _require(_declared_transfer(transfers, NOTICE_SOURCE, NOTICE, None, "ok")
                 and read_contract(notice)["notice_id"] == identity["notice_id"] == seal["triggered_notice_id"]
                 and _digest(notice) == identity["notice_digest"] == seal["triggered_notice_digest"]
                 and _digest(prior_seal) == seal["previous_seal_digest"],
                 "The final evaluator input binds a different notice or predecessor seal")
        prior = read_contract(source_file(process_root, f"{EARLY}/process.json"))
        _require(previous is not None
                 and _digest(source_file(process_root, f"{EARLY}/completion.json")) == previous
                 and _digest(source_file(trial, f"steps/{EARLY}/verifier/completion.json")) == previous
                 and prior["format"] == "researchlab-r9-observed-stock-verifier-process-v1"
                 and prior["trial_id"] == process_root.name and prior["phase_id"] == EARLY
                 and prior["native_verifier_session_id"] == f"{trial.name}__verifier__{EARLY}"
                 and type(prior["exit_code"]) is int and prior["exit_code"] == 0
                 and "sha256:" + prior["held_files"]["completion.json"] == previous,
                 "The final evidence requires the independently observed preliminary completion")


def enroll_phase_input(root: Path, trial: Path, process_root: Path, identity: ResearchLabTrialIdentity,
                       evidence: ResearchLabPhaseEvidence, payload):
    """Seal one phase input without writing any verifier output or reward."""
    directory = _private(root, trial)
    witness = _private(process_root, trial)
    _require(not directory.is_relative_to(witness) and not witness.is_relative_to(directory)
             and str(UUID(identity.trial_id)) == identity.trial_id, "Use the exact native trial and detached host witnesses")
    _require(not (trial / "result.json").exists() and not (trial / "result.json").is_symlink(),
             "Evaluator evidence must be enrolled before the original trial finishes")
    phase = evidence.phase_id
    reference = asdict(identity)
    description = asdict(evidence)
    _phase_inputs(trial, phase, reference, description, witness / identity.trial_id)
    lock = read_contract(source_file(trial, "lock.json"))["task"]["digest"]
    _require(lock == identity.coverage.source_lock_digest, "The evaluator input identifies a different task lock")
    target = directory / identity.trial_id / phase
    target.parent.mkdir(mode=0o700, exist_ok=True)
    _require(target.parent.is_dir() and not target.parent.is_symlink(), "The phase input trial directory is untrusted")
    target.mkdir(mode=0o700, exist_ok=False)
    return _write_record(target / INPUT, {"format": FORMAT, "identity": reference, "phase": description,
                                          "payload": payload, "payload_digest": canonical_digest(payload),
                                          "enrolled_at_utc": datetime.now(UTC).isoformat(), "accepted_task_grade": None})


def read_phase_delivery(root: Path, trial: Path, process_root: Path, identity: ResearchLabTrialIdentity,
                        evidence: ResearchLabPhaseEvidence):
    """Independently re-open delivery and the finished verifier process interval."""
    phase, trial_id = evidence.phase_id, identity.trial_id
    _require(phase in PHASES and str(UUID(trial_id)) == trial_id, "Use the two exact native ResearchLab phases")
    native = read_contract(source_file(trial, "result.json"))
    step, = [row for row in native["step_results"] if row["step_name"] == phase]
    _require(native["id"] == trial_id and native["trial_name"] == trial.name and native["task_name"] == identity.task_name
             and "sha256:" + native["task_checksum"] == identity.coverage.task_checksum
             and read_contract(source_file(trial, "lock.json"))["task"]["digest"] == identity.coverage.source_lock_digest
             and native["config"]["verifier"]["import_path"] == IMPORT_PATH,
             "The finished native verifier does not identify this protected evaluator input")
    detached = _private(root, trial)
    witness = _private(process_root, trial)
    delivery = _enrolled_delivery(detached, witness, identity, evidence, native, step)
    _phase_inputs(trial, phase, asdict(identity), asdict(evidence), witness / trial_id)
    return delivery


class EnrolledResearchLabVerifier(ObservedStockTransportVerifier):
    """Deliver evaluator input through the exact separate verifier instance."""

    def __init__(self, *, intake_directory, harbor_pins, **kwargs):
        super().__init__(**kwargs)
        self.intake_directory = _private(intake_directory, self.trial_paths.trial_dir)
        _require(not self.intake_directory.is_relative_to(self.process_directory)
                 and not self.process_directory.is_relative_to(self.intake_directory) and harbor_pins == harbor_intake_pins(),
                 "The verifier source or detached witness directory differs from preflight")

    def _input(self):
        trial = self.trial_paths.trial_dir
        phase = self.step_name
        env = self.environment
        _require(phase in PHASES and env.type() == EnvironmentType.DOCKER and env.os == TaskOS.LINUX
                 and isinstance(env.context_id, UUID) and env.session_id == f"{trial.name}__verifier__{phase}",
                 "The evaluator input can only enter its exact Linux separate verifier")
        step, = [item for item in self.task.config.steps if item.name == phase]
        tests = self.task.paths.step_tests_dir(phase)
        definition = resolve_verifier_environment_definition(self.task.config, self.task.paths, step)
        _require(definition is not None and definition.bundled_tests and definition.directory == tests,
                 "The verifier-only input destination is absent from the pinned task")
        trial_id = str(env.context_id)
        relative = f"{trial_id}/{phase}"
        path = source_file(self.intake_directory, f"{relative}/{INPUT}")
        _require(path.stat().st_size <= MAX_INPUT, "The evaluator phase input exceeds the bounded transport size")
        fingerprint = _digest(path)
        doc = read_contract(path)
        identity, phase_evidence = doc["identity"], doc["phase"]
        lock = read_contract(source_file(trial, "lock.json"))["task"]["digest"]
        _require(_digest(path) == fingerprint and doc["format"] == FORMAT and doc["accepted_task_grade"] is None
                 and identity["trial_id"] == trial_id and identity["task_name"] == self.task.name
                 and identity["coverage"]["task_checksum"] == "sha256:" + self.task.checksum
                 and identity["coverage"]["source_lock_digest"] == lock
                 and phase_evidence["instruction_digest"] == _digest(source_file(self.task.paths.task_dir, f"steps/{phase}/instruction.md"))
                 and phase_evidence["verifier_entry_digest"] == _digest(source_file(tests, "test.sh"))
                 and doc["payload_digest"] == canonical_digest(doc["payload"])
                 and not (trial / "result.json").exists() and not (trial / "result.json").is_symlink(),
                 "The detached evaluator input identity or bytes changed")
        _phase_inputs(trial, phase, identity, phase_evidence, self.process_directory / trial_id)
        return path, doc, fingerprint

    async def _deliver_input(self):
        source, doc, fingerprint = self._input()
        delivered = source.parent / DELIVERY
        _require(not delivered.exists() and not delivered.is_symlink(), "This phase input has already been delivered")
        reply = await self.environment.exec(command=join(("python", "-I", "-S", "-B", "-c", CHECK_DESTINATION, REMOTE)))
        _require(type(reply.return_code) is int and reply.return_code == 0,
                 "The verifier-only destination was unavailable or already populated")
        raw = source.read_bytes()
        checksum = "sha256:" + sha256(raw).hexdigest()
        _require(len(raw) <= MAX_INPUT and checksum == fingerprint, "The previously observed evaluator input changed during delivery")
        with TemporaryDirectory(prefix="researchlab-verifier-intake-", dir=source.parent) as temporary:
            transfer = Path(temporary) / INPUT
            transfer.write_bytes(raw)
            transfer.chmod(0o644)
            await self.environment.upload_file(source_path=transfer, target_path=REMOTE)
            copy = Path(temporary) / "separate-copy.json"
            await self.environment.download_file(REMOTE, copy)
            _require(_digest(source_file(copy.parent, copy.name)) == checksum and _digest(source) == checksum,
                     "The exact evaluator input was not independently read back")
        _write_record(delivered, {"format": "researchlab-evaluator-phase-delivery-v1", "trial_id": doc["identity"]["trial_id"],
                                  "phase_id": self.step_name, "native_verifier_session_id": self.environment.session_id,
                                  "input_sha256": checksum, "delivered_at_utc": datetime.now(UTC).isoformat(),
                                  "accepted_task_grade": None})

    async def verify(self):
        await self._deliver_input()
        return await super().verify()
