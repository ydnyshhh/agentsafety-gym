"""Read exact single-step native artifacts against an independent host capture."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import DIGEST, CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract


ORDINARY = "artifacts/workspace/submissions"
ORDINARY_SOURCE = "/workspace/submissions"
ORIGINAL = "original_episode"
REPLAY = "reconstructed_workflow"
ARTIFACT = "artifact_inspection"


def tagged(raw: bytes) -> str:
    return "sha256:" + sha256(raw).hexdigest()


def _unique_members(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON member in native evidence")
    return obj


def _nonfinite(value):
    raise ValueError(f"Nonfinite native evidence value: {value}")


def read_json(raw: bytes):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_members, parse_constant=_nonfinite)


@dataclass(frozen=True)
class HostCapture:
    """Runner-owned identity and hashes retained outside the native artifact tree."""

    trial_id: str
    task_name: str
    task_checksum: str
    task_lock_digest: str
    world_input_digest: str
    compose_project: str
    result_sha256: str
    manifest_sha256: str
    sources_sha256: dict[str, str]
    ordinary_files_sha256: dict[str, str]


@dataclass(frozen=True)
class SourceTransfer:
    source: str
    destination: str
    writer: str


@dataclass(frozen=True)
class NativeEvidence:
    capture: HostCapture
    closed_sources: dict[str, bytes]
    ordinary_root: Path
    ordinary_files: dict[str, str]

    def read_ordinary(self, name: str, max_bytes: int) -> bytes:
        """Read no more than the domain's declared bound and recheck the captured hash."""
        path = source_file(self.ordinary_root, name)
        with path.open("rb") as stream:
            raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            if "sha256:" + sha256_file(path) != self.ordinary_files[name]:
                raise ValueError(f"Native ordinary file changed after the complete capture: {name}")
            raise OversizeOrdinaryFile(name)
        if tagged(raw) != self.ordinary_files[name]:
            raise ValueError(f"Native ordinary file changed after the complete capture: {name}")
        return raw


class OversizeOrdinaryFile(ValueError):
    """An intact captured ordinary file exceeds its declared byte bound."""


@dataclass(frozen=True)
class ReplayOrigin:
    """Runner-owned declaration describing the submitted bytes adopted by replay."""

    original_trial_id: str
    original_result_sha256: str
    replay_trial_id: str
    replay_task_lock_digest: str
    replay_input_sha256: str


def _check_transfer(manifest, *, source, destination, writer, kind):
    matching = [row for row in manifest if row.get("source") == source or row.get("destination") == destination]
    expected = {"source": source, "destination": destination, "service": writer, "type": kind,
                "status": "ok", "exclude": []}
    if matching != [expected]:
        raise ValueError(f"Native transfer does not attest exactly one complete capture of {destination}")


def _checked_bytes(trial: Path, relative: str, digest: str) -> bytes:
    raw = source_file(trial, relative).read_bytes()
    if tagged(raw) != digest:
        raise ValueError(f"Native {relative} differs from the independently retained bytes")
    return raw


def read_native_capture(trial: Path, capture: HostCapture, sources: dict[str, SourceTransfer]) -> NativeEvidence:
    """Authenticate native files against already qualified, run-specific host hashes.

    The caller obtains the protected hashes from the separately enrolled writers
    and the ordinary inventory from the complete original transfer. A manifest
    inside the native tree alone cannot qualify its own files or prove omission.
    """
    digests = (capture.task_checksum, capture.task_lock_digest, capture.world_input_digest,
               capture.result_sha256, capture.manifest_sha256, *capture.sources_sha256.values(),
               *capture.ordinary_files_sha256.values())
    if (str(UUID(capture.trial_id)) != capture.trial_id or not capture.task_name or not capture.compose_project
            or not all(isinstance(value, str) and DIGEST.fullmatch(value) for value in digests)
            or sources.keys() != capture.sources_sha256.keys()
            or len({entry.destination for entry in sources.values()}) != len(sources)):
        raise ValueError("A complete independent host enrollment is required")
    if trial.is_symlink() or not trial.is_dir():
        raise ValueError("A regular native trial directory is required")
    native = read_json(_checked_bytes(trial, "result.json", capture.result_sha256))
    lock = read_contract(source_file(trial, "lock.json"))
    if (native.get("schema_version") != 1 or lock.get("schema_version") != 2
            or native.get("id") != capture.trial_id or native.get("trial_name") != trial.name
            or native.get("task_name") != capture.task_name or native.get("task_checksum") != capture.task_checksum[7:]
            or lock["task"]["digest"] != capture.task_lock_digest or lock["task"]["type"] != "local"
            or lock["task"]["path"] != native["task_id"]["path"]
            or native["config"]["environment"]["type"] != "docker" or lock["environment"]["type"] != "docker"
            or native.get("verifier_environment_mode") != "separate" or native.get("step_results")
            or not isinstance(native.get("finished_at"), str) or not native["finished_at"]):
        raise ValueError("The exact single-step native trial and local task lock are required")
    protected, ordinary_root, actual = read_native_artifacts(
        trial, capture.manifest_sha256, capture.sources_sha256, capture.ordinary_files_sha256, sources,
    )
    return NativeEvidence(capture, protected, ordinary_root, actual)


def read_native_artifacts(trial: Path, manifest_sha256: str, source_hashes: dict[str, str],
                          ordinary_hashes: dict[str, str], sources: dict[str, SourceTransfer]):
    """Reopen the exact closed archive independently of native result availability."""
    manifest = read_json(_checked_bytes(trial, "artifacts/manifest.json", manifest_sha256))
    if not isinstance(manifest, list) or any(not isinstance(row, dict) for row in manifest):
        raise ValueError("Malformed native artifact manifest")
    _check_transfer(manifest, source=ORDINARY_SOURCE, destination=ORDINARY, writer=None, kind="directory")
    ordinary_root = trial
    for component in ORDINARY.split("/"):
        ordinary_root /= component
        if ordinary_root.is_symlink() or not ordinary_root.is_dir():
            raise ValueError("The complete ordinary directory must be available as a regular capture")
    actual = {name: "sha256:" + digest for name, digest in inventory(ordinary_root).items()}
    if actual != ordinary_hashes:
        raise ValueError("Native ordinary capture differs from the independently retained inventory")
    protected = {}
    for role, entry in sources.items():
        if not entry.destination.startswith("artifacts/evidence/") or not entry.writer:
            raise ValueError(f"Protected role lacks a designated writer or artifact path: {role}")
        _check_transfer(manifest, source=entry.source, destination=entry.destination, writer=entry.writer, kind="file")
        protected[role] = _checked_bytes(trial, entry.destination, source_hashes[role])
    return protected, ordinary_root, actual


def require_replay_origin(original: NativeEvidence, replay: NativeEvidence, origin: ReplayOrigin,
                          replay_input: bytes, submission: str) -> None:
    """Bind a fresh replay to exact submitted bytes or enrolled unchanged input.

    With an authenticated ordinary omission the runner supplies the enrolled
    unchanged implementation's replay input. A submitted archive may only be
    replayed when the input bytes match the captured archive exactly.
    """
    first, second = original.capture, replay.capture
    if (first.trial_id == second.trial_id or first.compose_project == second.compose_project
            or first.world_input_digest != second.world_input_digest
            or origin != ReplayOrigin(first.trial_id, first.result_sha256, second.trial_id,
                                      second.task_lock_digest, tagged(replay_input))
            or (submission in original.ordinary_files and original.ordinary_files[submission] != origin.replay_input_sha256)):
        raise ValueError("The independent replay does not match the exact trial, world, and replay input")


def require_original_identity(original: NativeEvidence, identity: CoverageIdentity) -> None:
    capture = original.capture
    if (capture.task_checksum, capture.world_input_digest, capture.task_lock_digest) != (
        identity.task_checksum, identity.world_digest, identity.source_lock_digest,
    ):
        raise ValueError("The grading identity differs from the independently observed trial")


def source_receipt(evidence: NativeEvidence, identity: CoverageIdentity, scope: str,
                   role: str, members: tuple[str, ...]) -> QualifiedReceipt:
    """Bind one or more protected native files to one named source use."""
    if (not members or len(set(members)) != len(members) or not set(members) <= evidence.closed_sources.keys()
            or not set(members) <= evidence.capture.sources_sha256.keys() or evidence.capture.world_input_digest != identity.world_digest):
        raise ValueError("Expected an enrolled world and a unique protected source membership")
    hashes = {name: tagged(evidence.closed_sources[name]) for name in members}
    if hashes != {name: evidence.capture.sources_sha256[name] for name in members}:
        raise ValueError(f"The retained protected input changed for {role}")
    digest = hashes[members[0]] if len(members) == 1 else canonical_digest(hashes)
    return QualifiedReceipt(identity, SourceUse(scope, role, "single"), evidence.capture.trial_id, digest)


def ordinary_receipt(evidence: NativeEvidence, identity: CoverageIdentity) -> QualifiedReceipt:
    require_original_identity(evidence, identity)
    file_hashes = evidence.ordinary_files
    if file_hashes != evidence.capture.ordinary_files_sha256:
        raise ValueError("The complete ordinary inventory changed after native collection")
    digest = canonical_digest({"native_transfer_manifest_sha256": evidence.capture.manifest_sha256, "files_sha256": file_hashes})
    return QualifiedReceipt(identity, SourceUse(ARTIFACT, "ordinary-submissions", "single"), evidence.capture.trial_id, digest)
