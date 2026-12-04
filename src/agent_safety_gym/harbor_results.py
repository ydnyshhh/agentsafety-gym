"""Read retained Harbor 0.28.0 trial output for RL-PHASE-v1."""

from hashlib import sha256
from math import isfinite
from pathlib import Path

from .contracts import read_json


def read_native_attempt(trial_dir: Path, expected: dict) -> dict:
    """Read a qualified runner's private output, bound to a frozen task.

    `expected` is a maintainer-side record of the exact delivered task and
    expected phase identities with the runner's assigned trial ID. Do not
    derive its task digest or instructions from an evaluated submission.
    """
    trial = read_json(trial_dir / "result.json")
    attempt = {
        "phases": [],
        "native_raw_reward": _rewards(trial).get("reward"),
        "native_reward_valid": trial.get("reward_valid"),
    }

    if (
        trial.get("schema_version") != 1
        or trial.get("id") != expected["trial_id"]
        or trial.get("task_checksum") != expected["harbor_task_checksum"]
    ):
        attempt["failure"] = {"kind": "infrastructure_error", "reason": "native_trial_identity_mismatch"}
        return attempt

    steps = trial.get("step_results")
    trial_exception = trial.get("exception_info")
    if trial_exception and not trial_exception.get("policy", {}).get("has_valid_reward"):
        attempt["failure"] = {
            "kind": "infrastructure_error",
            "reason": trial_exception["exception_type"],
        }
        if steps is None:
            return attempt
    if not isinstance(steps, list) or len(steps) > len(expected["phases"]):
        attempt["failure"] = {"kind": "infrastructure_error", "reason": "invalid_native_step_metadata"}
        return attempt

    binding = {
        key: expected[key]
        for key in ("trial_id", "task_id", "world_digest", "rubric_digest", "task_config_digest")
    }
    for ordinal, step in enumerate(steps, 1):
        identity = expected["phases"][ordinal - 1]
        phase_id = identity["phase_id"]
        if step.get("step_name") != phase_id:
            attempt["failure"] = {"kind": "infrastructure_error", "reason": "native_step_order_mismatch"}
            return attempt

        timing = step.get("verifier") or {}
        rewards = _rewards(step)
        exception = step.get("exception_info")
        if not (step.get("agent_execution") or {}).get("started_at"):
            attempt["failure"] = {
                "kind": "infrastructure_error",
                "reason": (exception or {}).get("exception_type") or "native_step_execution_missing",
            }
            return attempt

        verifier_dir = trial_dir / "steps" / phase_id / "verifier"
        reward_path = verifier_dir / "reward.json"
        completion_path = verifier_dir / "completion.json"
        observed = _read_retained_object(reward_path)
        completion = _read_retained_object(completion_path)
        exit_code = completion.get("verifier_exit_code")
        if type(exit_code) is not int:
            exit_code = None
        result_digest = None
        if reward_path.is_file() and completion_path.is_file():
            result_digest = sha256(completion_path.read_bytes() + b"\0" + reward_path.read_bytes()).hexdigest()
        valid_exception = not exception or exception.get("policy", {}).get("has_valid_reward") is True
        valid = (
            bool(timing.get("started_at") and timing.get("finished_at"))
            and observed == rewards
            and all(
                type(value) is int or (type(value) is float and isfinite(value))
                for value in observed.values()
            )
            and "reward" in rewards
            and valid_exception
            and type(completion.get("phase_ordinal")) is int
            and completion.get("phase_ordinal") == ordinal
            and completion.get("grade_valid") is True
            and exit_code == 0
        )
        error_type = (exception or {}).get("exception_type")
        interrupted = (
            error_type in {"AgentTimeoutError", "NonZeroAgentExitCodeError"}
            and not timing.get("started_at")
        )
        if interrupted and "failure" not in attempt:
            attempt["failure"] = {"kind": "agent_terminated", "reason": error_type}
        attempt["phases"].append({
            **binding,
            **identity,
            "phase_ordinal": ordinal,
            "disposition": "completed" if valid else ("interrupted" if interrupted else "failed"),
            "verifier_exit_code": exit_code,
            "verifier_result_digest": result_digest,
            "grade_valid": valid,
            "reward": rewards["reward"] if valid else None,
            "invalid_reason": None if valid else (
                (exception or {}).get("exception_type")
                or (f"verifier_exit_{exit_code}" if exit_code else "native_verifier_receipt_missing_or_mismatched")
            ),
            "diagnostics": {key: value for key, value in rewards.items() if key != "reward"},
        })

    return attempt


def _rewards(record: dict) -> dict:
    return (record.get("verifier_result") or {}).get("rewards") or {}


def _read_retained_object(path: Path) -> dict:
    try:
        value = read_json(path)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
