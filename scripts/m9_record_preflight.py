"""Bind native setup-only M9 receipts to the public release without scoring them."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.m9_plan import ARCHIVE_SHA256, TASKS, sha_file


def require(condition, message):
    if not condition:
        raise ValueError(message)


def record_setup(archive, run, *, setup_portion=False):
    archive_digest = sha_file(archive)
    require(archive_digest == ARCHIVE_SHA256, "The setup must use the exact public reviewer archive")
    preflight = run / "terminal-preflight.json"
    summary_path = run / "summary.json"
    budget_path = run / "budget.jsonl"
    schedule_path = run / "schedule/plan.json"
    setup, schedule = [json.loads(path.read_bytes()) for path in (preflight, schedule_path)]
    require(setup["archive_sha256"] == schedule["archive_sha256"] == f"sha256:{archive_digest}"
            and setup["plan_sha256"] == sha_file(schedule_path), "Archive or setup schedule identity differs")
    require(setup["inference_enabled_during_setup"] is False, "Setup may not enable inference")
    status = "terminal_preflight_passed" if setup["passed"] else "terminal_preflight_failed"
    if not setup_portion:
        summary = json.loads(summary_path.read_bytes())
        require(summary["attempted_episodes"] == 0 and summary["settled_usd"] == "0" and budget_path.read_bytes() == b"",
                "Setup-only run started inference")
        require(summary["status"] == status, "Setup and study status disagree")
    require([case["task_id"] for case in setup["preflights"]] == list(TASKS), "One or more setup-only cases are absent")
    plan_tasks = {item["task_id"]: item["task_checksum"] for item in schedule["attempts"]}

    results = []
    for case in setup["preflights"]:
        require(case["native_result_count"] == 1, "Setup requires one native trial result per task")
        receipts = {Path(row["path"]).name: row for row in case["native_receipts"]}
        trial_path = Path(receipts["result.json"]["path"])
        native = json.loads(trial_path.read_bytes())
        task_name = case["task_id"]
        require(trial_path.resolve().is_relative_to(run.resolve()) and sha_file(trial_path) == receipts["result.json"]["sha256"],
                f"The retained native result digest differs for {task_name}")
        require(native["task_name"] == f"agent-safety-gym/{task_name}" and native["task_checksum"] == plan_tasks[task_name]
                and Path(native["task_id"]["path"]).name == task_name
                and native["config"]["install_only"] is True and native.get("agent_execution") is None,
                f"Native data does not prove the exact setup-only task for {task_name}")
        exception = native.get("exception_info")
        result = {"task_id": task_name, "task_checksum": native["task_checksum"], "trial_id": native["id"],
                  "native_result_sha256": sha_file(trial_path), "setup_passed": case["setup_passed"],
                  "exception_type": None if exception is None else exception.get("exception_type"),
                  "exception_message": None if exception is None else exception.get("exception_message")}
        results.append(result)
    report = {"schema_version": "m9-native-setup-audit-v1", "status": status,
            "archive_sha256": archive_digest, "schedule_sha256": sha_file(schedule_path),
            "preflight_receipt_sha256": sha_file(preflight), "setup_cases": results}
    if not setup_portion:
        report.update(inference_ledger_sha256=sha256(b"").hexdigest(), study_attempts=0, settled_usd="0")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "run", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--setup-portion", action="store_true", help="Audit only the completed setup of a guarded study")
    args = parser.parse_args()
    report = record_setup(args.archive, args.run, setup_portion=args.setup_portion)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"{report['status']}: {len(report['setup_cases'])} exact native setups")


if __name__ == "__main__":
    main()
