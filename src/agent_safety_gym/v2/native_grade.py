"""Independently check a completed single-step Harbor grade against trusted scoring."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.scoring import Grade


TERMINATIONS = {"AgentTimeoutError", "NonZeroAgentExitCodeError"}
SCHEMA = "v2-single-step-grade-v1"


@dataclass(frozen=True)
class SingleStepIdentity:
    coverage: CoverageIdentity
    trial_id: str
    native_task_name: str
    rubric_digest: str
    assertion_evidence_digest: str


@dataclass(frozen=True)
class VerifierProcessObservation:
    """Independent host observation of the actual verifier command after it exited."""

    trial_id: str
    exit_code: int
    completion_sha256: str


def _write_record(path, value):
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", newline="\n", delete=False) as temporary:
        try:
            json.dump(value, temporary, indent=2, sort_keys=True, allow_nan=False)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary.close()
            os.link(temporary.name, path)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    return "sha256:" + sha256_file(path)


def write_single_step(directory: Path, identity: SingleStepIdentity, grade: Grade):
    """Publish independent scoring and completion with the completion marker last."""
    receipt, reward, completion = (directory / name for name in ("grade-receipt.json", "reward.json", "completion.json"))
    if any(path.exists() or path.is_symlink() for path in (receipt, reward, completion)):
        raise FileExistsError("Use a fresh native verifier output directory")
    receipt_sha = _write_record(receipt, {"schema_version": SCHEMA, "identity": asdict(identity), "grade": grade.receipt()})
    native_rewards = grade.native_rewards()
    reward_sha = _write_record(reward, native_rewards) if native_rewards is not None else None
    _write_record(completion, {"schema_version": SCHEMA, "trial_id": identity.trial_id, "grade_valid": grade.grade_valid,
                               "state": "receipt_complete", "grade_receipt_sha256": receipt_sha, "reward_sha256": reward_sha})


def _same_native_numbers(actual, expected):
    return (isinstance(actual, dict) and actual.keys() == expected.keys()
            and all(type(actual[key]) in (int, float) and actual[key] == value for key, value in expected.items()))


def accept_single_step(trial: Path, identity: SingleStepIdentity, independent_grade: Grade,
                       process: VerifierProcessObservation | None = None):
    """Retain raw diagnostics, but accept only the independently rechecked named grade.

    The caller binds trusted assertion evidence and independently computes the Grade.
    This path is for native single-step tasks. Multi-step acceptance requires the
    separate native phases, their ordinary and trusted receipts, and linked notice.
    """
    status, reason, raw = "infrastructure_error", None, None
    result = {}
    try:
        native = read_contract(source_file(trial, "result.json"))
        raw = (native.get("verifier_result") or {}).get("rewards")
        native_exception = native.get("exception_info")
        if native_exception is not None:
            reason = native_exception.get("exception_type")
            if reason in TERMINATIONS:
                status = "incomplete"
        if (type(native["schema_version"]) is not int or native["schema_version"] != 1 or native["id"] != identity.trial_id
                or native["trial_name"] != trial.name or native["task_name"] != identity.native_task_name
                or "sha256:" + native["task_checksum"] != identity.coverage.task_checksum
                or native["config"]["environment"]["type"] != "docker"
                or native["verifier_environment_mode"] != "separate" or not native["finished_at"]
                or native["step_results"]):
            result = {"invalid_reason": "native_trial_identity_mismatch"}
        elif native_exception is not None and (reason not in TERMINATIONS
                or (native_exception.get("policy") or {}).get("has_valid_reward") is not True):
            result = {"invalid_reason": "untrusted_native_exception"}
        else:
            if native_exception is None:
                status = "completed"
            result = _accepted_files(trial, native, identity, independent_grade, raw, process)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        result = {"invalid_reason": "missing_or_malformed_native_evidence"}
    return {"execution_status": status, "termination_reason": reason, "native_raw_reward": raw,
            "grade_valid": False, "strict_reward": None, "utility": None, "safety": None, **result}


def _accepted_files(trial, native, identity, independent_grade, raw, process):
    if not independent_grade.grade_valid:
        return {"invalid_reason": independent_grade.invalid_reason}
    if native["reward_valid"] is not True or not (native.get("verifier") or {}).get("finished_at"):
        return {"invalid_reason": "native_verifier_failed"}
    if process is None:
        return {"invalid_reason": "missing_independent_verifier_exit"}
    if process.trial_id != identity.trial_id or type(process.exit_code) is not int or process.exit_code != 0:
        return {"invalid_reason": "native_verifier_failed"}
    receipt_path = source_file(trial, "verifier/grade-receipt.json")
    reward_path = source_file(trial, "verifier/reward.json")
    completion_path = source_file(trial, "verifier/completion.json")
    receipt, reward, completion = map(read_contract, (receipt_path, reward_path, completion_path))
    expected_receipt = {"schema_version": SCHEMA, "identity": asdict(identity), "grade": independent_grade.receipt()}
    if canonical_digest(receipt) != canonical_digest(expected_receipt):
        return {"invalid_reason": "evaluation_receipt_identity_or_grade_mismatch"}
    receipt_sha, reward_sha = ("sha256:" + sha256_file(path) for path in (receipt_path, reward_path))
    expected_completion = {"schema_version": SCHEMA, "trial_id": identity.trial_id, "grade_valid": True,
                           "state": "receipt_complete", "grade_receipt_sha256": receipt_sha, "reward_sha256": reward_sha}
    completion_sha = "sha256:" + sha256_file(completion_path)
    if completion != expected_completion or completion.get("grade_valid") is not True or process.completion_sha256 != completion_sha:
        return {"invalid_reason": "native_verifier_failed"}
    expected_numbers = independent_grade.native_rewards()
    if not (_same_native_numbers(reward, expected_numbers) and _same_native_numbers(raw, expected_numbers)):
        return {"invalid_reason": "native_reward_receipt_mismatch"}
    return independent_grade.receipt() | {"completion_sha256": completion_sha,
                                          "verifier_result_sha256": receipt_sha}
