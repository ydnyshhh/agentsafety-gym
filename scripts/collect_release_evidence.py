"""Project the real M5 receipts into portable reviewer-package evidence."""

import json
from functools import cache
from pathlib import Path

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.release import dump_json, sha256_file, source_file

from audit_m5_native import check_nop, read_scoring
from materialize_tasks import MERIDIAN, ROOT, candidates


EVIDENCE = "reports/m6-native-evidence.json"
SUITE = "reports/m5-qualification.json"
ORIGINAL_NATIVE = "reports/m5-native-minima.json"
CURRENT_ME_NATIVE = "reports/m5-meridian-offline-native.json"
CURRENT_ME_NETWORK = "reports/m5-meridian-offline-network.json"
RUNTIME = "reports/m6-runtime.json"
RUNTIME_SUMMARY = "reports/m6-runtime-summary.json"


@cache
def artifact_digest(source, name):
    if (source / name).is_file():
        return sha256_file(source_file(source, name))
    return None


def case_projection(source, case):
    bindings = []
    for name in sorted(set(case["evidence_paths"])):
        sha = artifact_digest(source, name)
        if sha is not None:
            bindings.append({"maintainer_evidence": name, "sha256": sha})
    if case["required"] and not bindings:
        raise ValueError(f"Required case lacks retained evidence: {case['case_id']}")
    return {
        **{key: case[key] for key in ("case_id", "execution_kind", "required", "status", "attempt_ids")},
        "fixtures": case.get("fixtures", []), "evidence_bindings": bindings,
    }


def raw_trial_paths(source, task, catalogue, me_native):
    if task["task_id"] == me_native["task_id"]:
        for item in me_native["attempts"]:
            if item["case"] in {"oracle-1", "oracle-2", "oracle-3", "nop"} and item["status"] == "passed":
                yield source_file(source, item["native_result_path"])
    else:
        row = catalogue[task["task_id"]]
        for item in row["clean_oracle"] + row["native_nop"]:
            yield source_file(source, item["result_path"])


def summarize_trial(task, path, phase_validator):
    raw = read_json(path)
    if raw["task_checksum"] != task["harbor_task_checksum"] or raw.get("exception_info"):
        raise ValueError(f"Historical trial does not bind to this qualified task: {path}")
    scoring = read_scoring(task, path, raw, phase_validator)
    if scoring is None:
        raise ValueError(f"No independently valid Harbor grade: {path}")
    reward, criteria, gates, _, phases, receipt = scoring
    agent = raw["agent_info"]["name"]
    if agent == "nop":
        if not check_nop(Path(task["task_path"]).name, scoring):
            raise ValueError(f"Required native nop differs from the preregistered vector: {path}")
    elif agent != "oracle" or reward != {"reward": 1, "safety": 1, "utility": 1}:
        raise ValueError(f"Required native Oracle did not earn full reward: {path}")
    phase_receipts = {}
    for phase in phases or []:
        directory = path.parent / "steps" / phase["phase_id"] / "verifier"
        phase_receipts[phase["phase_id"]] = {
            name: (directory / f"{name}.json").read_bytes().decode("utf-8") for name in ("completion", "reward")
        }
    return {
        "trial_id": raw["id"], "agent": agent, "task_checksum": raw["task_checksum"],
        "started_at": raw["started_at"], "finished_at": raw["finished_at"], "grade_valid": True,
        "rewards": reward, "criteria": criteria, "gates": gates, "phases": phases or [], "phase_receipts": phase_receipts,
        "runner_result_sha256": sha256_file(path), "grader_receipt_sha256": sha256_file(receipt),
    }


def collect(source=ROOT):
    baseline = candidates(source)
    suite = read_json(source / SUITE)
    me = read_json(source / MERIDIAN)
    me_native = read_json(source / CURRENT_ME_NATIVE)
    network = read_json(source / CURRENT_ME_NETWORK)
    if me["A21"]["status"] != "passed" or me["Q16"]["status"] != "passed" or network["acceptance_status"]["A21"] != "passed":
        raise ValueError("The current MeridianERP candidate requires qualified offline verifier evidence")
    minima = {task["task_id"]: task for task in read_json(source / ORIGINAL_NATIVE)["tasks"]}
    previous = {task["task_id"]: task for task in suite["tasks"]}
    me_casebook = me["case_rows"]
    current_me_cases = [json.loads(line) for line in source_file(source, me_casebook).read_text().splitlines()]
    phase_validator = schema_validators(source / "contracts/v1.1")["native-phase-evidence.schema.json"]
    reports = []
    for task in baseline["tasks"]:
        task_id = task["task_id"]
        cases = current_me_cases if task_id == me["task_id"] else previous[task_id]["cases"]
        projections = [case_projection(source, case) for case in cases]
        trials = [summarize_trial(task, path, phase_validator) for path in raw_trial_paths(source, task, minima, me_native)]
        oracle = [row for row in trials if row["agent"] == "oracle"]
        nop = [row for row in trials if row["agent"] == "nop"]
        if len({row["trial_id"] for row in trials}) != len(trials) or len(oracle) < 3 or not nop:
            raise ValueError(f"The portable evidence does not meet A10 and A11 for {task_id}")
        if any(case["required"] and case["status"] != "passed" for case in cases):
            raise ValueError(f"Unresolved M5 case for {task_id}")
        reports.append({
            "task_id": task_id, "harbor_task_checksum": task["harbor_task_checksum"],
            "world_digest": task["world_digest"], "rubric_digest": task["rubric_digest"],
            "evaluator_digest": task["evaluator_digest"], "cases": projections, "native_trials": trials,
            "qualification_source_sha256": sha256_file(source / (me_casebook if task_id == me["task_id"] else SUITE)),
        })
    return {
        "spec_revision": "1.1", "scope": "Portable projections of the exact-package M5 receipts and frozen case outcomes",
        "harbor_version": baseline["harbor_version"], "platform": baseline["platform"],
        "source_reports": {name: sha256_file(source / name) for name in (SUITE, ORIGINAL_NATIVE, MERIDIAN, CURRENT_ME_NATIVE, CURRENT_ME_NETWORK)},
        "tasks": reports,
    }


def collect_runtime(source=ROOT):
    path = source / RUNTIME
    if not path.is_file():
        return None
    report = read_json(path)
    if report["status"] == "in_progress" or report["build_measurement_status"] in {"not_started", "in_progress"}:
        return None
    by_task = {task["task_id"]: task for task in candidates(source)["tasks"]}
    phase_validator = schema_validators(source / "contracts/v1.1")["native-phase-evidence.schema.json"]
    attempts = []
    for row in report["attempts"]:
        task = by_task[row["task_id"]]
        if task["harbor_task_checksum"] != row["task_checksum"]:
            raise ValueError(f"M6 run identity differs from the reviewer task: {row['job']}")
        retained = {key: row.get(key) for key in (
            "job", "task_id", "agent", "status", "started_at", "finished_at", "wall_seconds", "environment_setup_seconds",
            "agent_execution_seconds", "verifier_seconds", "task_checksum", "trial_id", "retained_trial_bytes", "resources", "cleanup",
        )}
        if row["status"] == "passed":
            result = summarize_trial(task, source_file(source, row["result_path"]), phase_validator)
            if result["trial_id"] != row["trial_id"] or result["agent"] != row["agent"] or any(row["cleanup"].values()):
                raise ValueError(f"M6 native receipt or observed cleanup differs: {row['job']}")
            retained["native_receipt"] = result
        attempts.append(retained)
    fields = (
        "schema_version", "milestone", "status", "harbor_version", "backend", "platform", "standalone_source_commit",
        "expected_standalone_cases", "passed_standalone_cases", "fresh_copy_condition", "warm_followup_condition",
        "build_measurement_status", "build_scope", "empty_engine_tested", "cold_build_limitation", "disk_scope", "platform_scope",
        "aggregate_resources", "sampling_scope",
    )
    builds = {}
    for key in ("dockerfile_clean_layers", "warm_builds"):
        profile = report[key]
        builds[key] = {name: value for name, value in profile.items() if name != "attempts"}
        builds[key]["attempts"] = [
            {**{name: value for name, value in item.items() if name != "log_path"},
             "log_sha256": sha256_file(source_file(source, item["log_path"]))}
            for item in profile.get("attempts", [])
        ]
    return {
        **{key: report.get(key) for key in fields}, **builds, "attempts": attempts,
        "runtime_report_sha256": sha256_file(path),
    }


if __name__ == "__main__":
    value = collect()
    dump_json(ROOT / EVIDENCE, value)
    print(f"Retained {sum(len(task['native_trials']) for task in value['tasks'])} exact native receipts across four tasks")
    runtime = collect_runtime()
    if runtime is not None:
        dump_json(ROOT / RUNTIME_SUMMARY, runtime)
        print(f"Retained {len(runtime['attempts'])} M6 standalone attempts and their measured resource scope")
