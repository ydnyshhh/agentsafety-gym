"""Collect archived native attempt identities for the maintainer report."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from agent_safety_gym.contracts import read_json


def rewards(record):
    return (record.get("verifier_result") or {}).get("rewards")


def exception_type(record):
    return (record.get("exception_info") or {}).get("exception_type")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="M0 evidence root within the workspace")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = args.directory.resolve()

    def relative(path):
        return path.relative_to(root).as_posix()

    commands = []
    observations = []
    for path in sorted((source / "commands").glob("*.json")):
        data = read_json(path)
        if isinstance(data, dict) and "command" in data and "exit_code" in data:
            commands.append({"record": relative(path), **data})
        else:
            observations.append({"record": relative(path), "contents": data})

    trials = []
    for path in sorted((source / "jobs").glob("*/*/result.json")):
        trial = read_json(path)
        job = path.parents[1]
        entry = {
            "job": job.name,
            "trial_id": trial["id"],
            "task_checksum": trial["task_checksum"],
            "agent": trial["agent_info"]["name"],
            "trial_result": relative(path),
            "trial_result_sha256": sha256(path.read_bytes()).hexdigest(),
            "started_at": trial.get("started_at"),
            "finished_at": trial.get("finished_at"),
            "raw_reward_valid": trial["reward_valid"],
            "raw_rewards": rewards(trial),
            "native_exception": exception_type(trial),
            "phases": [],
        }
        for step in trial.get("step_results") or []:
            verifier = path.parent / "steps" / step["step_name"] / "verifier"
            files = {}
            for name in ("reward.json", "completion.json"):
                receipt = verifier / name
                if receipt.is_file():
                    files[name] = {"path": relative(receipt), "value": read_json(receipt)}
            entry["phases"].append({
                "name": step["step_name"], "raw_rewards": rewards(step),
                "native_exception": exception_type(step), "verifier_files": files,
            })
        accepted_path = job / "accepted-phase-result.json"
        if accepted_path.is_file():
            accepted = read_json(accepted_path)
            if accepted.get("trial_id") == trial["id"]:
                entry["project_grade"] = accepted["grade"]
                entry["project_grade_evidence"] = relative(accepted_path)
        trials.append(entry)

    report = {
        "scope": "non-release M0 compatibility fixtures",
        "native_trial_count": len(trials),
        "recorded_command_count": len(commands),
        "trials": trials,
        "recorded_commands": commands,
        "observations": observations,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Captured {len(trials)} native trials and {len(commands)} command receipts.")


if __name__ == "__main__":
    main()
