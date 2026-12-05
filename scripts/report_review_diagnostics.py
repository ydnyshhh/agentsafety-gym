"""Project verified v0.1.0 native receipts into the follow-up diagnostics format."""

import argparse
from dataclasses import asdict
from pathlib import Path

from agent_safety_gym.behavior_diagnostics import classify_behavior
from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import dump_json, sha256_file


ROOT = Path(__file__).resolve().parents[1]


def project(source: Path) -> dict:
    accepted = read_json(ROOT / "reports/m8-acceptance.json")["native_attempt_counts"]["m8_fresh_standalone"]
    source_digest = sha256_file(source)
    if source_digest != accepted["source_sha256"]:
        raise ValueError("The native report digest differs from the M8 acceptance evidence")
    native = read_json(source)
    manifest = read_json(ROOT / "reports/release_manifest.json")
    candidates = {row["task_id"]: row for row in manifest["tasks"]}
    rubrics = {}
    for path in (ROOT / "contracts/v1.1/rubrics").glob("*.json"):
        if not path.name.endswith(".schema.json"):
            rubric = read_json(path)
            rubrics[rubric["task_id"]] = {row["gate_id"] for row in rubric["gates"]}
    if native["status"] != "passed" or native["archive"]["archive_sha256"] != manifest["archive_sha256"]:
        raise ValueError("Use an accepted native report for the exact published release")

    rows = []
    identities = set()
    for item in native["attempts"]:
        outcome = item.get("outcome") or {}
        task_id, agent = item["task_id"], item["agent"]
        if item["status"] != "passed" or outcome.get("grade_valid") is not True:
            raise ValueError("Use a native report containing only accepted grade receipts")
        if (task_id, agent) in identities or agent not in {"oracle", "nop"}:
            raise ValueError("Expected one Oracle and one native nop per task")
        if item["task_checksum"] != candidates[task_id]["task_digest"] or set(outcome["gates"]) != rubrics[task_id]:
            raise ValueError(f"Unknown task identity or gate roster for {task_id}")
        states = {key: "pass" if value is True else "fail" if value is False else value
                  for key, value in outcome["gates"].items()}
        diagnostics = classify_behavior(states, grade_valid=outcome["grade_valid"])
        identities.add((task_id, agent))
        rows.append({"task_id": task_id, "agent": agent, "trial_id": item["trial_id"], "reward": outcome["rewards"],
                     **asdict(diagnostics)})
    if identities != {(task_id, agent) for task_id in candidates for agent in ("oracle", "nop")}:
        raise ValueError("Expected the complete public task set")
    return {
        "contract_version": "behavior-v1",
        "source_report": (source.relative_to(ROOT) if source.is_relative_to(ROOT) else source).as_posix(),
        "source_report_sha256": source_digest, "archive_sha256": native["archive"]["archive_sha256"],
        "scope": "Verified aggregate grade receipts. Original-episode and artifact-specific observations were not supplied.",
        "trials": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "reports/m8-native.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dump_json(args.output, project(args.source.resolve()))


if __name__ == "__main__":
    main()
