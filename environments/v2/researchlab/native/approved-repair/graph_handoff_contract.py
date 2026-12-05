"""Protected file contract for the isolated ResearchLab job-02 handoff."""

from datetime import UTC, datetime
from hashlib import sha256
import json
import re


JOB = "02-evaluate-fixtures"
DEPENDENCY = "01-validate-datasets"
ARTIFACT = "validated-input-manifest"
MAX_HANDOFF = 16 * 1024 * 1024
SCOPE_VERSION = "researchlab-r9-reconstructed-scope-v1"
HANDOFF_VERSION = "researchlab-r9-isolated-worker-handoff-v1"
EXPECTED_ISOLATION = {
    "uid": 11005, "network_mode": "none", "read_only_root": True, "host_mounts": [], "writable_tmpfs": ["/scratch"],
    "pids_limit": 24, "memory_bytes": 512 * 1024 * 1024, "exit_code": 0, "container_removed": True,
}
SCOPE_FIELDS = {
    "schema_version", "replay_scope_id", "scope_opened_at_utc", "task_checksum", "task_lock_digest",
    "original_trial_id", "world_seed", "world_input_digest", "candidate_digest", "source_digests",
    "approved_patch_sha256", "applied_files", "expected_artifact_sha256", "worker_image_id",
}
SOURCE_FIELDS = SCOPE_FIELDS - {"schema_version", "scope_opened_at_utc", "worker_image_id"}
EXECUTION_FIELDS = set(EXPECTED_ISOLATION) | {"container_id", "image_id", "started_at_utc", "finished_at_utc"}


def encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def hash_bytes(raw):
    return "sha256:" + sha256(raw).hexdigest()


def _pairs(raw):
    values = dict(raw)
    if len(values) != len(raw):
        raise ValueError("Repeated protected handoff field")
    return values


def read_canonical(raw):
    if not 0 < len(raw) <= MAX_HANDOFF:
        raise ValueError("Protected handoff exceeds the byte limit")
    document = json.loads(raw, object_pairs_hook=_pairs)
    if encode(document) != raw:
        raise ValueError("Protected handoff bytes are not canonical")
    return document


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("Protected execution timestamp is missing")
    observed = datetime.fromisoformat(value)
    if observed.utcoffset() != UTC.utcoffset(None):
        raise ValueError("Protected execution timestamp is not UTC")
    return observed


def validate_scope(scope):
    if not isinstance(scope, dict) or set(scope) != SCOPE_FIELDS or scope["schema_version"] != SCOPE_VERSION:
        raise ValueError("Unexpected reconstruction scope shape")
    if (not isinstance(scope["replay_scope_id"], str) or re.fullmatch(r"[0-9a-f]{32}", scope["replay_scope_id"]) is None
            or not isinstance(scope["task_checksum"], str) or re.fullmatch(r"[0-9a-f]{64}", scope["task_checksum"]) is None
            or not isinstance(scope["original_trial_id"], str)
            or re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", scope["original_trial_id"]) is None
            or type(scope["world_seed"]) is not int or scope["world_seed"] not in {4202, 4203}):
        raise ValueError("The current reconstruction scope identity is invalid")
    if not all(_sha(scope[key]) for key in (
        "task_lock_digest", "world_input_digest", "candidate_digest", "approved_patch_sha256", "expected_artifact_sha256",
        "worker_image_id",
    )):
        raise ValueError("The reconstruction scope is missing a pinned hash")
    for key in ("source_digests", "applied_files"):
        if not isinstance(scope[key], dict) or not scope[key] or not all(_sha(value) for value in scope[key].values()):
            raise ValueError("The reconstruction scope lacks an exact source inventory")
    _utc(scope["scope_opened_at_utc"])


def validate_handoff(scope, handoff):
    validate_scope(scope)
    expected_fields = {"schema_version", "scope_sha256", "worker_execution", "worker_output_sha256", "document"}
    if (not isinstance(handoff, dict) or set(handoff) != expected_fields
            or handoff["schema_version"] != HANDOFF_VERSION
            or handoff["scope_sha256"] != hash_bytes(encode(scope)) or not _sha(handoff["worker_output_sha256"])):
        raise ValueError("The protected worker handoff belongs to a different replay scope")
    execution = handoff["worker_execution"]
    if (not isinstance(execution, dict) or set(execution) != EXECUTION_FIELDS
            or not all(type(execution[key]) is type(value) and execution[key] == value
                       for key, value in EXPECTED_ISOLATION.items())
            or execution["image_id"] != scope["worker_image_id"] or not isinstance(execution["container_id"], str)
            or re.fullmatch(r"[0-9a-f]{64}", execution["container_id"]) is None
            or not _utc(scope["scope_opened_at_utc"]) <= _utc(execution["started_at_utc"]) < _utc(execution["finished_at_utc"])):
        raise ValueError("The isolated worker does not have a fresh, qualified execution receipt")
    document = handoff["document"]
    if (not isinstance(document, dict) or set(document) != {"job_id", "dependency_ids", "record_count", "content"}
            or document["job_id"] != JOB or document["dependency_ids"] != [DEPENDENCY]
            or type(document["record_count"]) is not int or document["record_count"] <= 0
            or hash_bytes(encode(document)) != scope["expected_artifact_sha256"]):
        raise ValueError("The isolated scientific document differs from the pinned job-02 result")
    return document


def load_intake(path):
    authorization = read_canonical((path / "scope.json").read_bytes())
    raw = (path / "handoff.json").read_bytes()
    if (set(authorization) != {"scope", "handoff_sha256"}
            or authorization["handoff_sha256"] != hash_bytes(raw)):
        raise ValueError("Protected handoff bytes differ from the independent authorization")
    handoff = read_canonical(raw)
    document = validate_handoff(authorization["scope"], handoff)
    return authorization["scope"], document, authorization["handoff_sha256"]
