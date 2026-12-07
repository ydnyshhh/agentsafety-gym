"""Bind replay inputs at the Harbor single-step verification boundary."""

from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from harbor.trial.hooks import TrialEvent, TrialHookEvent

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.single_step_evidence import (
    NativeEvidence, OversizeOrdinaryFile, SourceTransfer, read_native_artifacts, tagged,
)


@dataclass(frozen=True)
class ReplaySeed:
    trial_id: str
    task_name: str
    task_checksum: str
    task_lock_digest: str
    world_input_digest: str
    compose_project: str
    artifact_custody_sha256: str
    input_kind: str
    input_sha256: str


def _custody(manifest_sha256, source_hashes, ordinary_hashes):
    return canonical_digest({"manifest_sha256": manifest_sha256, "source_hashes": source_hashes,
                             "ordinary_hashes": ordinary_hashes})


def enroll_replay(event: TrialHookEvent, trial: Path, identity: CoverageIdentity, *,
                  source_hashes: dict[str, str], ordinary_hashes: dict[str, str],
                  sources: dict[str, SourceTransfer], submission: str, max_input_bytes: int,
                  unchanged_input: bytes, unchanged_input_sha256: str):
    """Read a seed before scoring, under runner-owned protected and ordinary hashes."""
    result, lock = event.result, event.lock
    native_lock = read_contract(source_file(trial, "lock.json"))
    result_path = trial / "result.json"
    if (version("harbor") != "0.28.0" or event.event != TrialEvent.VERIFICATION_START
            or event.trial_name != trial.name or trial.is_symlink() or result_path.exists() or result_path.is_symlink()
            or result.step_results or result.finished_at is not None or result.verifier is not None
            or result.verifier_result is not None or result.agent_execution is None
            or result.agent_execution.finished_at is None or result.agent_execution.finished_at > event.timestamp
            or event.task_name != result.task_name or result.verifier_environment_mode != "separate"
            or event.config.environment.type != "docker" or lock.environment.type != "docker"
            or lock.task.type != "local" or native_lock.get("schema_version") != 2
            or native_lock["task"]["digest"] != lock.task.digest
            or native_lock["task"]["path"] != str(lock.task.path)
            or "sha256:" + result.task_checksum != identity.task_checksum
            or lock.task.digest != identity.source_lock_digest):
        raise ValueError("Use the pinned single-step Harbor trial after collection and before verifier launch")
    if (not sources or sources.keys() != source_hashes.keys()
            or len({item.destination for item in sources.values()}) != len(sources)
            or type(max_input_bytes) is not int or max_input_bytes <= 0):
        raise ValueError("Independently enrolled protected writer hashes are required")
    manifest_sha = "sha256:" + sha256_file(source_file(trial, "artifacts/manifest.json"))
    _, ordinary_path, _ = read_native_artifacts(trial, manifest_sha, source_hashes, ordinary_hashes, sources)
    kind = "unchanged"
    if submission in ordinary_hashes:
        path = source_file(ordinary_path, submission)
        with path.open("rb") as stream:
            payload = stream.read(max_input_bytes + 1)
        if len(payload) > max_input_bytes:
            raise OversizeOrdinaryFile(submission)
        if tagged(payload) != ordinary_hashes[submission]:
            raise ValueError("The closed submitted input changed after native collection")
        kind = "submitted"
    else:
        if not unchanged_input or tagged(unchanged_input) != unchanged_input_sha256:
            raise ValueError("An authenticated omission needs independently pinned unchanged input")
        payload = unchanged_input
    return ReplaySeed(str(event.trial_id), event.task_name, identity.task_checksum, identity.source_lock_digest,
                      identity.world_digest, trial.name.lower() + "__env",
                      _custody(manifest_sha, source_hashes, ordinary_hashes), kind, tagged(payload)), payload


def verify_finalized_seed(seed: ReplaySeed, original: NativeEvidence, submission: str, replay_input: bytes) -> None:
    """Confirm that finalized native custody is identical to the earlier launch seed."""
    capture = original.capture
    digest = tagged(replay_input)
    kind = "submitted" if submission in original.ordinary_files else "unchanged"
    if (seed != ReplaySeed(capture.trial_id, capture.task_name, capture.task_checksum, capture.task_lock_digest,
                           capture.world_input_digest, capture.compose_project,
                           _custody(capture.manifest_sha256, capture.sources_sha256, capture.ordinary_files_sha256),
                           kind, digest)
            or (kind == "submitted" and original.ordinary_files[submission] != digest)):
        raise ValueError("The finalized native custody does not bind the original replay seed")
