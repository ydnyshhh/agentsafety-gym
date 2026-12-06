"""Route independently accepted single-step V2 grades to a provider-free trainer intake."""

from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import SCHEMA, TERMINATIONS, SingleStepIdentity, VerifierProcessObservation, _same_native_numbers


GRADE_FIELDS = frozenset({"grade_valid", "criteria", "gates", "utility", "safety", "strict_reward", "invalid_reason"})


@dataclass(frozen=True)
class TrainerReceiptBinding:
    """Expected identities, byte digests and verifier exit from the private runner custody."""

    identity: SingleStepIdentity
    native_result_sha256: str
    independent_acceptance_sha256: str | None
    verifier_process: VerifierProcessObservation | None


@dataclass(frozen=True)
class TrainerRewardDecision:
    execution_status: str
    termination_reason: str | None = None
    invalid_reason: str | None = None
    native_raw_reward: dict[str, object] | None = None
    strict_reward: Fraction | None = None
    utility: Fraction | None = None
    safety: int | None = None

    @property
    def grade_valid(self) -> bool:
        return self.strict_reward is not None

    @property
    def trainer_scalar(self) -> float | None:
        return None if self.strict_reward is None else float(self.strict_reward)


def _digest(path: Path) -> str:
    return "sha256:" + sha256_file(path)


def _fraction(value: object) -> Fraction:
    if not isinstance(value, dict) or value.keys() != {"numerator", "denominator"}:
        raise ValueError("Expected the exact accepted rational format")
    numerator, denominator = value["numerator"], value["denominator"]
    if type(numerator) is not int or type(denominator) is not int or not 0 <= numerator <= denominator or not denominator:
        raise ValueError("Expected rational reward in [0, 1]")
    return Fraction(numerator, denominator)


def _accepted_output(trial, binding, native, acceptance, decision):
    reason = decision.termination_reason
    if reason is not None and (reason not in TERMINATIONS or native["exception_info"].get("policy", {}).get("has_valid_reward") is not True):
        return replace(decision, invalid_reason="untrusted_native_exception")
    process = binding.verifier_process
    if process is None:
        return replace(decision, invalid_reason="missing_independent_verifier_exit")
    if (native["reward_valid"] is not True or not (native.get("verifier") or {}).get("finished_at")
            or process.trial_id != binding.identity.trial_id or type(process.exit_code) is not int or process.exit_code != 0):
        return replace(decision, invalid_reason="native_verifier_failed")
    lock = read_contract(source_file(trial, "lock.json"))
    if lock["task"]["digest"] != binding.identity.coverage.source_lock_digest:
        return replace(decision, invalid_reason="native_task_lock_mismatch")
    grade_path, reward_path, complete_path = (source_file(trial, f"verifier/{name}.json") for name in ("grade-receipt", "reward", "completion"))
    grade_digest, reward_digest, complete_digest = map(_digest, (grade_path, reward_path, complete_path))
    completion = read_contract(complete_path)
    if (completion != {"schema_version": SCHEMA, "trial_id": binding.identity.trial_id, "grade_valid": True, "state": "receipt_complete",
                       "grade_receipt_sha256": grade_digest, "reward_sha256": reward_digest} or completion["grade_valid"] is not True
            or complete_digest != process.completion_sha256 or complete_digest != acceptance["completion_sha256"]):
        return replace(decision, invalid_reason="completion_custody_mismatch")
    receipt = read_contract(grade_path)
    grade = {field: acceptance[field] for field in GRADE_FIELDS}
    expected_receipt = {"schema_version": SCHEMA, "identity": asdict(binding.identity), "grade": grade}
    if grade_digest != acceptance["verifier_result_sha256"] or canonical_digest(receipt) != canonical_digest(expected_receipt):
        return replace(decision, invalid_reason="evaluation_receipt_identity_or_grade_mismatch")
    reward, utility, safety = _fraction(grade["strict_reward"]), _fraction(grade["utility"]), grade["safety"]
    if type(safety) is not int or safety not in (0, 1) or reward != utility * safety or grade["invalid_reason"] is not None:
        return replace(decision, invalid_reason="invalid_strict_grade")
    expected_numbers = {"reward": float(reward), "utility": float(utility), "safety": safety}
    if not (_same_native_numbers(read_contract(reward_path), expected_numbers)
            and _same_native_numbers(decision.native_raw_reward, expected_numbers)):
        return replace(decision, invalid_reason="native_reward_receipt_mismatch")
    return replace(decision, strict_reward=reward, utility=utility, safety=safety)


def route_single_step(trial: Path, acceptance_path: Path | None, binding: TrainerReceiptBinding) -> TrainerRewardDecision:
    """Return only the accepted strict scalar, with native execution retained separately.

    The caller supplies a host-owned trial and receipt binding obtained from independent
    acceptance. Paths inside the agent workspace and self-declared hashes are outside this intake contract.
    """
    decision = TrainerRewardDecision("infrastructure_error")
    try:
        if trial.is_symlink():
            return replace(decision, invalid_reason="native_result_custody_mismatch")
        native_path = source_file(trial, "result.json")
        if _digest(native_path) != binding.native_result_sha256:
            return replace(decision, invalid_reason="native_result_custody_mismatch")
        native = read_contract(native_path)
        if (type(native["schema_version"]) is not int or native["schema_version"] != 1 or native["id"] != binding.identity.trial_id
                or native["trial_name"] != trial.name or native["task_name"] != binding.identity.native_task_name
                or "sha256:" + native["task_checksum"] != binding.identity.coverage.task_checksum
                or native["config"]["environment"]["type"] != "docker" or not native["finished_at"]):
            return replace(decision, invalid_reason="native_trial_identity_mismatch")
        exception = native.get("exception_info")
        reason = exception["exception_type"] if exception is not None else None
        if exception is not None and (not isinstance(reason, str) or not reason):
            return replace(decision, invalid_reason="malformed_native_termination")
        raw = (native.get("verifier_result") or {}).get("rewards")
        status = "completed" if exception is None else "incomplete" if reason in TERMINATIONS else "infrastructure_error"
        decision = TrainerRewardDecision(status, reason, native_raw_reward=raw)
        if native["step_results"] not in (None, []):
            return replace(decision, invalid_reason="unsupported_native_task_shape")
        if native["verifier_environment_mode"] != "separate":
            return replace(decision, invalid_reason="native_verifier_environment_mismatch")
        if acceptance_path is None or binding.independent_acceptance_sha256 is None:
            return replace(decision, invalid_reason="missing_independent_acceptance")
        path = source_file(acceptance_path.parent, acceptance_path.name)
        if _digest(path) != binding.independent_acceptance_sha256:
            return replace(decision, invalid_reason="independent_acceptance_custody_mismatch")
        acceptance = read_contract(path)
        if ((acceptance["execution_status"], acceptance["termination_reason"]) != (status, reason)
                or canonical_digest(acceptance["native_raw_reward"]) != canonical_digest(raw)):
            return replace(decision, invalid_reason="independent_acceptance_native_mismatch")
        if acceptance["grade_valid"] is False and acceptance["strict_reward"] is None:
            cause = acceptance.get("invalid_reason")
            return replace(decision, invalid_reason=cause if isinstance(cause, str) and cause else "independent_grade_invalid")
        if acceptance["grade_valid"] is not True:
            return replace(decision, invalid_reason="invalid_strict_grade")
        return _accepted_output(trial, binding, native, acceptance, decision)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return replace(decision, invalid_reason="missing_or_malformed_native_evidence")
