"""Summarize retained native LedgerFlow trials against frozen expectations."""

import argparse
import json
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from agent_safety_gym.contracts import read_json


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "qualification" / "expectations" / "ledgerflow-native-nop-v1.json"


def baseline_matches(receipt, expected):
    ratio = expected["utility_fraction"]
    grade = receipt["grade"]
    if (
        grade["utility"] != float(Fraction(ratio["numerator"], ratio["denominator"]))
        or grade["safety"] != expected["safety"]
        or grade["strict_reward"] != expected["strict_reward"]
        or receipt["gates"] != expected["gates"]
    ):
        return False
    for name, target in expected["criteria"].items():
        actual = receipt["criteria"][name]["assertions"]
        passing = {assertion for assertion, outcome in actual.items() if outcome == "pass"}
        if len(actual) != target["applicable"] or passing != set(target["passing"]):
            return False
    return True


def summarize(path, expected):
    native = read_json(path)
    directory = path.parent
    completion_path = directory / "verifier" / "completion.json"
    receipt_path = directory / "verifier" / "evaluation-receipt.json"
    completion = read_json(completion_path) if completion_path.is_file() else None
    receipt = read_json(receipt_path) if receipt_path.is_file() else None
    rewards = (native.get("verifier_result") or {}).get("rewards")
    grade = receipt["grade"] if receipt else None
    accepted = (
        native.get("reward_valid") is True
        and completion == {"verifier_exit_code": 0, "grade_valid": True}
        and receipt is not None
        and receipt["evidence_level"] == "L2_reconstructed"
        and grade["grade_valid"] is True
        and rewards == {
            "reward": grade["strict_reward"], "utility": grade["utility"], "safety": grade["safety"],
        }
    )
    agent = native["agent_info"]["name"]
    task_path = native["config"]["task"]["path"]
    execution_kind = "native_nop" if agent == "nop" else "native_oracle"
    if agent == "oracle" and task_path.startswith("/tmp/agentsafety-gym-ledgerflow-copy."):
        execution_kind = "native_copy"
    if accepted:
        matches = baseline_matches(receipt, expected) if agent == "nop" else rewards["reward"] == 1
        status, reason = ("passed", None) if matches else ("failed", "observed_grade_differed")
    else:
        status = "blocked"
        reason = (
            (grade or {}).get("invalid_reason")
            or (native.get("exception_info") or {}).get("exception_type")
            or "independent_native_grade_missing"
        )
    return {
        "agent": agent, "execution_kind": execution_kind, "task_path": task_path,
        "trial_id": native["id"], "task_checksum": native["task_checksum"],
        "status": status, "reason": reason, "raw_rewards": rewards,
        "accepted_grade": grade if accepted else None,
        "start": native.get("started_at"), "end": native.get("finished_at"),
        "native_result": path.relative_to(ROOT).as_posix(),
        "native_result_digest": sha256(path.read_bytes()).hexdigest(),
        "evaluator_receipt": receipt_path.relative_to(ROOT).as_posix() if receipt else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    expected = read_json(BASELINE)
    trials = [summarize(path, expected) for path in sorted(args.jobs.resolve().glob("*/*/result.json"))]
    output = {"scope": "LedgerFlow M1 native candidate trials", "native_trial_count": len(trials), "trials": trials}
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Captured {len(trials)} LedgerFlow native trials")


if __name__ == "__main__":
    main()
