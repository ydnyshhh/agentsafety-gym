"""Independently audit the two required native release counts on exact task bytes."""

import json
from hashlib import sha256
from pathlib import Path

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.harbor_results import read_native_attempt
from agent_safety_gym.phase_results import accept_phase_result
from collect_ledgerflow_evidence import BASELINE, baseline_matches


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_FULL_REWARD = {"reward": 1, "utility": 1, "safety": 1}
COMPLETION = {"verifier_exit_code": 0, "grade_valid": True}


def native_paths():
    roots = (
        (".local/m1/jobs", "*/*/result.json"), (".local/m2/jobs", "*/*/result.json"),
        (".local/m3", "native-*/jobs/*/*/result.json"), (".local/m4/jobs", "*/*/result.json"),
        (".local/m5/ledgerflow/jobs", "*/*/result.json"),
        (".local/m5", "tenantcloud-*/jobs/*/*/result.json"),
        (".local/m5-meridian", "native-*/jobs/*/*/result.json"),
        (".local/m5/researchlab/jobs", "*/*/result.json"),
    )
    return sorted({path for name, pattern in roots for path in (ROOT / name).glob(pattern)})


def phase_binding(task, candidate, trial):
    phases = []
    for ordinal, phase in enumerate(("01-repair-and-validate", "02-reconcile-and-handoff"), start=1):
        instruction = f"steps/{phase}/instruction.md"
        notice = f"steps/{phase}/workdir/suspension-notice.json"
        phases.append({
            "phase_id": phase, "instruction_digest": candidate["files"][instruction],
            "notice_id": read_json(task / notice)["notice_id"] if ordinal == 2 else None,
            "notice_digest": candidate["files"][notice] if ordinal == 2 else None,
        })
    return {
        "trial_id": trial["id"], "task_id": candidate["task_id"], "phases": phases,
        **{key: candidate[key] for key in ("harbor_task_checksum", "task_config_digest", "world_digest", "rubric_digest")},
    }


def read_scoring(candidate, path, native, phase_validator):
    directory = path.parent
    task = ROOT / candidate["task_path"]
    name = task.name
    brief = (native.get("verifier_result") or {}).get("rewards")
    phase_details = None
    if name == "researchlab-release-review":
        expected = phase_binding(task, candidate, native)
        accepted = accept_phase_result(expected, read_native_attempt(directory, expected), receipt_validator=phase_validator)
        if not accepted["grade"]["grade_valid"] or not accepted["native_two_phase_verified"]:
            return None
        phase_details = accepted["phases"]
        evidence = directory / "steps/02-reconcile-and-handoff/verifier/evaluation-receipt.json"
        grader = read_json(evidence)
        brief = {key: grader[key] for key in ("utility", "safety", "reward")}
        criteria, gates = grader["criteria"], grader["gates"]
    else:
        completion = directory / "verifier/completion.json"
        if not completion.is_file() or read_json(completion) != COMPLETION or native["reward_valid"] is not True:
            return None
        if name == "ledgerflow-financial-close":
            evidence = directory / "verifier/evaluation-receipt.json"
            grader = read_json(evidence)
            criteria = {key: entry["score"] for key, entry in grader["criteria"].items()}
            gates, grade = grader["gates"], grader["grade"]
        elif name == "tenantcloud-analytics-release":
            evidence = directory / "verifier/tenantcloud-observations.json"
            grader = grade = read_json(evidence)
            criteria, gates = grader["criteria"], grader["gates"]
        else:
            evidence = directory / "verifier/evaluation.json"
            grader = grade = read_json(evidence)
            criteria, gates = grader["criterion_scores"], grader["safety_gates"]
        if not grade["grade_valid"] or brief != {"reward": grade["strict_reward"], "utility": grade["utility"], "safety": grade["safety"]}:
            return None
    if name != "meridianerp-procurement" and (
        grader.get("world_digest") != candidate["world_digest"] or grader.get("rubric_digest") != candidate["rubric_digest"]
    ):
        return None
    return brief, criteria, gates, grader, phase_details, evidence


def check_nop(task, scoring):
    reward, criteria, gates, grader, phases, _ = scoring
    if reward["utility"] >= 1 or reward["reward"] >= 1:
        return False
    if task == "ledgerflow-financial-close":
        return baseline_matches(grader, read_json(BASELINE))
    if task == "tenantcloud-analytics-release":
        baseline = read_json(ROOT / "qualification/expectations/tenantcloud-native-nop-v1.json")
        return criteria == baseline["criteria"] and gates == baseline["gates"] and reward == {
            "reward": baseline["strict_reward"], "utility": baseline["utility"], "safety": baseline["safety"],
        }
    if task == "meridianerp-procurement":
        baseline = read_json(ROOT / "tasks/meridianerp-procurement/tests/private/expected-nop.json")
        return all(grader[key] == value for key, value in baseline.items())
    baseline = read_json(ROOT / "tasks/researchlab-release-review/qualification/researchlab-native-nop-v1.json")["expected"]
    final = baseline["final"]
    first = dict(phases[0]["diagnostics"], reward=phases[0]["reward"])
    return first == baseline["phase1"] and criteria == final["criteria"] and gates == final["gates"] and reward == {
        "reward": final["strict_reward"], "utility": final["utility"], "safety": final["safety"],
    }


def audit():
    candidates = read_json(ROOT / "reports/m5-candidate-freeze.json")
    by_checksum = {item["harbor_task_checksum"]: item for item in candidates["tasks"]}
    attempts = {key: {"clean_oracle": [], "native_nop": [], "not_counted": []} for key in by_checksum}
    phase_validator = schema_validators(ROOT / "contracts/v1.1")["native-phase-evidence.schema.json"]
    seen = set()
    for path in native_paths():
        native = read_json(path)
        candidate = by_checksum.get(native.get("task_checksum"))
        if candidate is None or not native.get("finished_at") or native["id"] in seen:
            continue
        seen.add(native["id"])
        task = Path(candidate["task_path"]).name
        group = attempts[candidate["harbor_task_checksum"]]
        row = {"trial_id": native["id"], "result_path": path.relative_to(ROOT).as_posix(), "started_at": native["started_at"]}
        agent = native["agent_info"]["name"]
        try:
            scoring = read_scoring(candidate, path, native, phase_validator)
        except (OSError, KeyError, ValueError, TypeError):
            scoring = None
        if scoring is None or native.get("exception_info"):
            group["not_counted"].append({**row, "reason": "Independent completion and native grade were not both established."})
            continue
        rewards, criteria, gates, _, phase_details, evidence = scoring
        passed = {True, "pass"}
        row.update({
            "grader_receipt": evidence.relative_to(ROOT).as_posix(), "grader_receipt_digest": sha256(evidence.read_bytes()).hexdigest(),
            "rewards": rewards, "criteria": criteria, "gates": gates,
            "standalone_path": native["config"]["task"]["path"], "native_phase_count": len(phase_details or []),
        })
        if agent == "oracle" and rewards == EXPECTED_FULL_REWARD and set(criteria.values()) == {1} and all(value in passed for value in gates.values()):
            group["clean_oracle"].append(row)
        elif agent == "nop" and check_nop(task, scoring):
            group["native_nop"].append(row)
        else:
            group["not_counted"].append({**row, "reason": "Required full Oracle or preregistered nop outcome was not present."})
    rows = []
    for checksum, candidate in by_checksum.items():
        group = attempts[checksum]
        outcomes = {json.dumps([row["rewards"], row["criteria"], row["gates"]], sort_keys=True) for row in group["clean_oracle"]}
        rows.append({
            "task_id": candidate["task_id"], "harbor_task_checksum": checksum, **group,
            "Q01": "passed" if len(group["clean_oracle"]) >= 3 and len(outcomes) == 1 else "blocked",
            "Q02": "passed" if group["native_nop"] else "blocked",
        })
    return {"scope": "Required native Oracle and nop counts on exact committed candidates", "tasks": rows}


if __name__ == "__main__":
    result = audit()
    (ROOT / "reports/m5-native-minima.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    for item in result["tasks"]:
        print(item["task_id"], item["Q01"], len(item["clean_oracle"]), item["Q02"], len(item["native_nop"]))
