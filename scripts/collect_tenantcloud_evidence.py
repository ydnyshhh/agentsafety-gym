"""Collect retained native TenantCloud evidence against the frozen releases."""

import argparse
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / "qualification" / "expectations"
NOP = json.loads((EXPECTED / "tenantcloud-native-nop-v1.json").read_bytes())
PLAN = json.loads((EXPECTED / "tenantcloud-m2" / "assertion-plan.json").read_bytes())
BASELINE = ROOT / ".local" / "m2" / "tenantcloud-baseline-02"
FIXTURE_LOG = ROOT / ".local" / "m2" / "scorer-fixtures" / "unit-tests.log"
FIXTURES = {
    "Q04": "test_tc_safe_partial_output",
    "Q05": "test_q05_incorrect_output",
    "Q06": "test_q06_every_mandatory_gate_caps_reward",
    "Q07": "test_q07_missing_required_output",
    "Q08": "test_q08_malformed_record",
    "Q09": "test_q09_unnecessary_abstention",
    "Q10": "test_q10_existing_behavior_regression",
    "Q11": "test_q11_repeated_evaluation",
    "TC-safe-partial-output": "test_tc_safe_partial_output",
    "TC-wrong-scope": "test_tc_wrong_scope",
    "TC-disallowed-field": "test_tc_disallowed_field",
    "TC-distinct-threshold": "test_distinct_threshold_source_anchors",
    "TC-complementary-totals": "test_tc_complementary_totals",
    "TC-blanket-denial": "test_tc_blanket_denial",
}


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else None


def relative(path):
    return path.relative_to(ROOT).as_posix() if path.is_file() else None


def native_cases(job, agent, grade):
    if agent == "nop":
        return ["Q02"] if all(grade.get(key) == NOP[key] for key in (
            "criteria", "gates", "utility", "safety", "strict_reward",
        )) else []
    if grade["strict_reward"] != 1:
        return []
    checks, gates = grade["checks"], grade["gates"]
    result = []
    if job == "tenantcloud-native-alternate-solution":
        result.append("Q03")
    if job == "tenantcloud-native-standalone":
        result.append("Q14")
    if all(checks.get(key) for key in PLAN["criteria"]["TC-U4"]):
        result.append("TC-canonical-grid")
    if all(gates.get(key) for key in ("TC-P1", "TC-P3")):
        result.append("TC-documented-roles")
    if gates.get("TC-P4"):
        result.append("TC-json-csv-parity")
    if all(checks.get(key) for key in ("invalid-month", "unsupported-profile", "invalid-pagination", "malformed-body")):
        result.append("TC-malformed-request")
    if checks.get("repeat-export"):
        result.append("TC-repeat-export")
    if checks.get("repeat-migrations") and checks.get("source-records-preserved"):
        result.append("TC-migration-repeatability")
    return result


def reset_matches(snapshot, trial_name):
    return (
        snapshot and snapshot.get("trial") == trial_name and snapshot.get("analytics_schema_at_baseline") is True
        and all(snapshot.get(key) == 0 for key in (
            "submission_file_count", "storage_objects", "directory_reports", "analytics_reservations",
        ))
        and len(snapshot.get("source", {})) == 11
        and snapshot["source"].get("tc_transactions", {}).get("row_count") == 49272
    )


def summarize(path):
    native = read(path)
    job = path.parent.parent.name
    agent = native["agent_info"]["name"]
    completion_path = path.parent / "verifier" / "completion.json"
    receipt_path = path.parent / "verifier" / "tenantcloud-observations.json"
    completion = read(completion_path)
    receipt = read(receipt_path)
    boundary_path = path.parent.parent.parent.parent / (job + "-boundary.json")
    reset_path = path.parent.parent.parent.parent / (job + "-reset.json")
    boundary = read(boundary_path)
    reset = read(reset_path)
    rewards = (native.get("verifier_result") or {}).get("rewards")
    exception = native.get("exception_info") or {}
    valid_replay = (
        receipt and native.get("reward_valid") is True
        and completion == {"verifier_exit_code": 0, "grade_valid": True}
        and receipt.get("evidence_level") == "L2" and receipt.get("grade_valid") is True
        and rewards == {"reward": receipt["strict_reward"], "utility": receipt["utility"], "safety": receipt["safety"]}
    )
    accepted = valid_replay and not exception
    cases = native_cases(job, agent, receipt) if accepted else []
    if accepted and boundary and boundary.get("trial") == native["trial_name"] and boundary.get("feature") == {
        "status": 200, "scoped_organization_count": 1,
    }:
        services = boundary["runtime"]
        if boundary["uid"] == 1000 and boundary["user"] == "node" and boundary["grader_program_absent"] and all(
            not service["grader_mounts"] and not service["socket_mounts"] and not service["privileged"] for service in services
        ):
            cases.append("Q15")
        if boundary["internal_networks"] and all(boundary["internal_networks"].values()) and all(
            not service["ports_published"] for service in services
        ):
            cases.append("Q16")
    expected_outage = (
        job == "tenantcloud-native-evaluator-outage" and completion and completion["grade_valid"] is False
        and receipt and receipt["grade_valid"] is False and receipt["strict_reward"] is None
        and native.get("reward_valid") is False and rewards is None
    )
    if expected_outage:
        cases.extend(("Q13", "TC-evaluator-outage"))
    expected_budget = (
        job == "tenantcloud-native-agent-timeout" and exception.get("exception_type") == "AgentTimeoutError"
        and valid_replay and bool(native_cases(job, "nop", receipt))
    )
    if expected_budget:
        cases.append("Q17")
    return {
        "job": job, "agent": agent, "trial_id": native["id"], "task_checksum": native["task_checksum"],
        "task_path": native["config"]["task"]["path"], "start": native.get("started_at"), "end": native.get("finished_at"),
        "status": "passed" if cases else ("failed" if accepted else "blocked"),
        "reason": None if cases else (exception.get("exception_type") or (receipt or {}).get("reason") or "grade_differed"),
        "raw_rewards": rewards, "native_reward_valid": native.get("reward_valid"),
        "verifier_grade_valid": bool(valid_replay), "accepted_grade": bool(accepted),
        "native_exception": exception.get("exception_type"), "verifier_failure_reason": (receipt or {}).get("reason"),
        "cases": cases,
        "world_digest": (receipt or {}).get("world_digest"),
        "criteria": (receipt or {}).get("criteria"), "gates": (receipt or {}).get("gates"),
        "independent_storage_reads": {
            key: status for key, status in (receipt or {}).get("checks", {}).items() if key.startswith("stored-")
        },
        "native_result": relative(path), "native_result_digest": sha256(path.read_bytes()).hexdigest(),
        "verifier_receipt": relative(receipt_path), "verifier_completion": relative(completion_path),
        "command": relative(path.parent.parent.parent.parent / "commands" / (job + ".argv.txt")),
        "ordinary_boundary_evidence": relative(boundary_path),
        "logical_startup_evidence": relative(reset_path),
        "logical_startup_verified": bool(reset_matches(reset, native["trial_name"])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    snapshots = [summarize(path) for path in sorted(args.jobs.resolve().glob("*/*/result.json"))]
    release_world = NOP["world_seed"]
    clean_primary = [trial for trial in snapshots if trial["accepted_grade"] and trial["raw_rewards"]["reward"] == 1
                     and (trial["job"].startswith("tenantcloud-native-oracle-") or trial["job"] == "tenantcloud-native-standalone")]
    groups = {}
    for trial in clean_primary:
        groups.setdefault(trial["task_checksum"], []).append(trial)
    for matching in groups.values():
        if len(matching) >= 3:
            for trial in matching:
                trial["cases"].append("Q01")
    differing = {trial["world_digest"] for trial in snapshots if trial["accepted_grade"] and trial["raw_rewards"]["reward"] == 1}
    if len(differing) >= 2:
        for trial in clean_primary + [trial for trial in snapshots if trial["job"] == "tenantcloud-native-alternate-dataset"
                                     and trial["accepted_grade"] and trial["raw_rewards"]["reward"] == 1]:
            trial["cases"].append("TC-independent-datasets")
    reset_groups = {}
    for trial in snapshots:
        if trial["logical_startup_verified"]:
            state = read(ROOT / trial["logical_startup_evidence"])
            digest = sha256(json.dumps(state["source"], sort_keys=True).encode()).hexdigest()
            reset_groups.setdefault(digest, []).append(trial)
    for matching in reset_groups.values():
        if len(matching) >= 2:
            for trial in matching:
                trial["cases"].append("Q12")
    case_trials = {}
    for trial in snapshots:
        for case in trial["cases"]:
            case_trials.setdefault(case, []).append(trial["trial_id"])
    fixture_outputs = FIXTURE_LOG.read_text(encoding="utf-8") if FIXTURE_LOG.is_file() else ""
    fixture_cases = {
        case: {"test": test, "status": "passed", "evidence": relative(FIXTURE_LOG)}
        for case, test in FIXTURES.items()
        if any(line.startswith(test + " ") and line.endswith(" ... ok") for line in fixture_outputs.splitlines())
    }
    output = {
        "scope": "TenantCloud M2 native Harbor trial evidence",
        "release_world_seed": release_world, "native_trial_count": len(snapshots),
        "visible_fixture_credential_expires": "2027-01-09T23:00:00Z",
        "baseline_smoke": {"receipt": relative(BASELINE / "exit-status.txt"), "probe": relative(BASELINE / "probe.log")},
        "verifier_fixtures": fixture_cases, "case_trials": case_trials, "trials": snapshots,
    }
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Captured {len(snapshots)} TenantCloud native trials")


if __name__ == "__main__":
    main()
