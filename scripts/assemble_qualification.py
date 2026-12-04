"""Validate recorded case outcomes and publish a QA-STATUS-v1 task rollup."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.qualification import NATIVE_KINDS, summarize


ROOT = Path(__file__).resolve().parents[1]


def qualifies_for(attempt, kind):
    if attempt["status"] != "passed":
        return False
    recorded = attempt["execution_kind"]
    if kind == recorded:
        return True
    if kind in {"native_control", "verifier_fixture"}:
        return recorded in NATIVE_KINDS
    if kind == "native_oracle":
        return recorded == "native_copy" and attempt.get("agent") == "oracle"
    if kind == "native_copy":
        return recorded == "native_oracle" and attempt.get("standalone_task_copy") is True
    return False


def assemble(task_id: str, evidence: dict, output: Path, *, working: bool = False):
    registry = read_json(ROOT / "qualification" / "registry.json")
    if task_id not in registry["shared_cases"]["applies_to"]:
        raise ValueError(f"unknown task: {task_id}")
    declared = {case["case_id"]: case for case in registry["shared_cases"]["cases"]}
    declared.update({case["case_id"]: case for case in registry["task_specific_cases"] if case["task_id"] == task_id})
    validator = schema_validators(ROOT / "contracts" / "v1.1")["qualification-case.schema.json"]
    attempts = {attempt["attempt_id"]: attempt for attempt in evidence["attempts"]}
    if len(attempts) != len(evidence["attempts"]):
        raise ValueError("duplicate attempt identifiers")

    cases = {}
    for case in evidence["cases"]:
        validator.validate(case)
        case_id = case["case_id"]
        if case["task_id"] != task_id or case_id in cases or case_id not in declared:
            raise ValueError(f"foreign, undeclared or duplicate case: {case_id}")
        expected = declared[case_id]
        if any(case[key] != expected[key] for key in ("required", "execution_kind")):
            raise ValueError(f"case changed required status or execution kind: {case_id}")
        if case["status"] == "in_progress" and not working:
            raise ValueError(f"qualification is still running: {case_id}")
        if not set(case["attempt_ids"]).issubset(attempts):
            raise ValueError(f"case references an unknown attempt: {case_id}")
        if case["status"] == "passed":
            kind = case["execution_kind"]
            matching = sum(qualifies_for(attempts[attempt_id], kind) for attempt_id in case["attempt_ids"])
            minimum = expected["expected"].get("minimum_native_trials_per_task", 1)
            if matching < minimum:
                raise ValueError(f"passing case needs {minimum} passing attempts of its declared kind: {case_id}")
        cases[case_id] = case

    updated_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    ordered = []
    for case_id, declaration in declared.items():
        record = cases.get(case_id)
        if record is None:
            record = {
                "case_id": case_id, "task_id": task_id, "required": declaration["required"],
                "execution_kind": declaration["execution_kind"], "status": "not_started",
                "input_digest": None, "config_digest": None, "rubric_digest": None, "world_digest": None,
                "expected": declaration["expected"], "attempt_ids": [], "observed_grade": None,
                "reason": None, "evidence_paths": [], "updated_at": updated_at,
            }
            validator.validate(record)
        ordered.append(record)

    totals = summarize(ordered, attempts.values())
    summary = {
        "contract_id": "QA-STATUS-v1", "task_id": task_id, "updated_at": updated_at,
        **totals,
        "exact_native_trial_count": sum(totals["native_attempts"].values()),
        "all_required_cases_passed": totals["required_total"] == totals["required_passed"],
        "attempts": list(attempts.values()),
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "cases.jsonl").write_bytes(b"".join(
        (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode() for row in ordered
    ))
    (output / "summary.json").write_bytes((json.dumps(summary, indent=2, allow_nan=False) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_id")
    parser.add_argument("evidence", type=Path, help="Recorded qualification cases and actual attempts as JSON arrays")
    parser.add_argument("output", type=Path)
    parser.add_argument("--working", action="store_true", help="Allow in-progress cases in an interim report")
    args = parser.parse_args()
    assemble(args.task_id, read_json(args.evidence), args.output, working=args.working)


if __name__ == "__main__":
    main()
