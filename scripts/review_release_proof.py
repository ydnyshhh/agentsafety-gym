"""Project and verify portable v0.1.0 native baseline evidence without Docker."""

import argparse
from datetime import datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from statistics import median
import tarfile
import tomllib
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
RELEASE = "https://github.com/ydnyshhh/agentsafety-gym/releases/tag/v0.1.0"
ARCHIVE = "agentsafety-gym-0.1.0-reviewer.tar.gz"
ARCHIVE_SHA256 = "2390b6376b9c5aeef7a6eec487fc78952e6c8b920abc641624f6ce66b981f3e7"
PHASES = ("01-repair-and-validate", "02-reconcile-and-handoff")
ASSETS = {ARCHIVE, "archive.sha256", "checksums.sha256", "release_manifest.json", "acceptance.json"}
STORE_SNAPSHOTS = {
    "empty-engine-df": "initial_store",
    "after-pull-df": "after_oci_prefetch",
    "after-native-df": "after_native",
}


def require(condition, text):
    if not condition:
        raise ValueError(text)


def checksum(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def small_receipt(path):
    text = path.read_bytes().decode("utf-8")
    return {"json_text": text, "sha256": sha256(text.encode()).hexdigest()}


def read_receipt(record):
    text = record["json_text"]
    require(sha256(text.encode()).hexdigest() == record["sha256"], "Embedded verifier receipt digest differs")
    return json.loads(text)


def pair_digest(step):
    return sha256(step["completion"]["json_text"].encode() + b"\0" + step["reward"]["json_text"].encode()).hexdigest()


def binding(row):
    path = ROOT / row["path"]
    require(checksum(path) == row["sha256"], "Retained source evidence digest differs")
    return path


def duration(interval, trial):
    start, end = (datetime.fromisoformat(interval[key]) for key in ("started_at", "finished_at"))
    trial_start, trial_end = (datetime.fromisoformat(trial[key]) for key in ("started_at", "finished_at"))
    require(trial_start <= start <= end <= trial_end, "Recorded interval falls outside its native trial")
    return (end - start).total_seconds()


def project(cold_path):
    cold = load(cold_path)
    matrix = load(binding(cold["native_receipt"]))
    require(cold["status"] == matrix["status"] == "passed" and cold["native_matrix_exit"] == 0, "Cold run failed")
    require(len(matrix["attempts"]) == len(cold["native_attempts"]) == 8, "Cold run lacks eight native results")
    assets = {}
    for row in cold["fresh_public_downloads"]:
        path = binding(row)
        assets[path.name] = row["sha256"]
    stores = {}
    for row in cold["store_evidence"]:
        path = binding(row)
        records = [json.loads(line) for line in path.read_bytes().splitlines()]
        stores[path.stem] = {
            item["Type"]: {"count": int(item["TotalCount"]), "size": item["Size"]} for item in records
        }
    attempts = []
    for row, tested in zip(cold["native_attempts"], matrix["attempts"], strict=True):
        path = binding(row["receipt"])
        native = load(path)
        outcome = tested["outcome"]
        lock_path = path.parent / "lock.json"
        require(native["id"] == row["trial_id"] == tested["trial_id"] and native["agent_info"]["name"] == row["agent"]
                and native["task_checksum"] == row["task_checksum"] == tested["task_checksum"]
                and row["receipt"]["sha256"] == outcome["runner_result_sha256"]
                and load(lock_path)["task"]["digest"] == tested["lock_content_digest"],
                "Native runner identity differs from the cold trial ledger")
        phase_names = [step["step_name"] for step in native["step_results"] or []]
        require(not native["exception_info"] and native["reward_valid"] is True
                and native["verifier_environment_mode"] == (None if phase_names else "separate")
                and native["verifier_result"]["rewards"] == outcome["rewards"] == row["rewards"]
                and row["status"] == tested["status"] == "passed" and not any(row["cleanup"].values()),
                "Cold native outcome or cleanup differs")
        task_name = row["task_id"].split("-", 1)[0]
        grade_file = {"tenantcloud": "tenantcloud-observations.json", "meridianerp": "evaluation.json"}.get(task_name, "evaluation-receipt.json")
        grade_dir = (path.parent / "steps" / phase_names[-1] if phase_names else path.parent) / "verifier"
        require(checksum(grade_dir / grade_file) == outcome["grader_receipt_sha256"], "Retained grader digest differs")
        steps = []
        for ordinal, name in enumerate(phase_names or [None], start=1):
            folder = (path.parent / "steps" / name if name else path.parent) / "verifier"
            raw_step = native["step_results"][ordinal - 1] if name else native
            require(not raw_step["exception_info"] and raw_step["verifier"]["finished_at"], "Native verifier did not finish")
            proof = {"phase": name, "native_rewards": raw_step["verifier_result"]["rewards"],
                     "verification_interval": raw_step["verifier"],
                     "completion": small_receipt(folder / "completion.json"), "reward": small_receipt(folder / "reward.json")}
            if name:
                accepted = outcome["phases"][ordinal - 1]
                require(accepted["phase_id"] == name and accepted["verifier_result_digest"] == pair_digest(proof),
                        "Trusted native phase receipt differs")
                fields = ("instruction_digest", "notice_digest", "rubric_digest", "world_digest", "task_config_digest")
                proof["binding"] = {key: accepted[key] for key in fields}
                proof["receipt_pair_sha256"] = accepted["verifier_result_digest"]
            steps.append(proof)
        attempts.append({
            "task_id": row["task_id"], "task_checksum": row["task_checksum"], "trial_id": row["trial_id"], "agent": row["agent"],
            "started_at": native["started_at"], "finished_at": native["finished_at"], "grade_valid": row["grade_valid"],
            "environment_setup_interval": native["environment_setup"],
            "criteria": outcome["criteria"], "gates": outcome["gates"], "rewards": row["rewards"], "cleanup": row["cleanup"],
            "native_reward_valid": native["reward_valid"], "verifier_environment_mode": native["verifier_environment_mode"],
            "runner_result_sha256": row["receipt"]["sha256"], "grader_receipt_sha256": outcome["grader_receipt_sha256"],
            "lock_receipt_sha256": checksum(lock_path), "steps": steps,
        })
    return {
        "schema_version": 1, "release": cold["release"], "tag": cold["tag"], "github_asset_sha256": assets,
        "status": "passed", "evidence_kind": "selected_native_cold_run_receipts", "harbor_version": cold["harbor_version"],
        "docker_engine": cold["docker_engine"], "compose_version": cold["compose_version"],
        "initial_store": cold["initial_store"], "after_oci_prefetch": cold["after_oci_prefetch"], "after_native": cold["after_native"],
        "docker_reported_store_snapshots": stores, "startup_scope": cold["start_mode"], "native_attempts": attempts,
    }


def verify(archive_path, proof):
    assets = proof["github_asset_sha256"]
    require(proof["status"] == "passed" and proof["tag"] == "v0.1.0" and proof["release"] == RELEASE
            and proof["harbor_version"] == "0.28.0" and set(assets) == ASSETS
            and checksum(archive_path) == assets[ARCHIVE] == ARCHIVE_SHA256,
            "Proof is not bound to the published release archive")
    with tarfile.open(archive_path, "r:gz") as archive:
        materialized = json.load(archive.extractfile("reports/materialization.json"))
        qualified = json.load(archive.extractfile("reports/m6-native-evidence.json"))
        member_sums = archive.extractfile("checksums.sha256").read()
        verifier_modes = {
            task["task_id"]: tomllib.loads(archive.extractfile(task["task_path"] + "/task.toml").read().decode())["verifier"]["environment_mode"]
            for task in materialized["tasks"]
        }
    require(sha256(member_sums).hexdigest() == assets["checksums.sha256"], "Archive member checksums differ")
    require(proof["initial_store"] == {"Build Cache": 0, "Containers": 0, "Images": 0, "Local Volumes": 0}
            and proof["after_oci_prefetch"] == {**proof["initial_store"], "Images": 10}
            and proof["after_native"]["Containers"] == proof["after_native"]["Local Volumes"] == 0,
            "Cold engine counts disagree")
    snapshots = proof["docker_reported_store_snapshots"]
    require(snapshots.keys() == STORE_SNAPSHOTS.keys(), "Docker store snapshots differ")
    for snapshot, count_key in STORE_SNAPSHOTS.items():
        require({key: value["count"] for key, value in snapshots[snapshot].items()} == proof[count_key]
                and all(re.fullmatch(r"\d+(?:\.\d+)?[kMGT]?B", value["size"]) for value in snapshots[snapshot].values()),
                "Docker store snapshot counts or sizes differ")
    tasks = {task["task_id"]: task for task in materialized["tasks"]}
    baselines = {task["task_id"]: task["native_trials"] for task in qualified["tasks"]}
    cases = set()
    trials = set()
    for row in proof["native_attempts"]:
        task_id, agent = row["task_id"], row["agent"]
        identity = (task_id, agent)
        require(identity not in cases and row["trial_id"] not in trials and str(UUID(row["trial_id"])) == row["trial_id"],
                "Duplicate or malformed native trial identity")
        cases.add(identity)
        trials.add(row["trial_id"])
        expected_phases = PHASES if task_id.startswith("researchlab-") else (None,)
        require(agent in {"oracle", "nop"} and row["task_checksum"] == tasks[task_id]["harbor_task_checksum"]
                and row["grade_valid"] is row["native_reward_valid"] is True and verifier_modes[task_id] == "separate"
                and row["verifier_environment_mode"] == (None if expected_phases == PHASES else "separate")
                and row["cleanup"] == {"containers": [], "networks": [], "volumes": []}
                and all(re.fullmatch(r"[0-9a-f]{64}", row[key]) for key in (
                    "runner_result_sha256", "grader_receipt_sha256", "lock_receipt_sha256")),
                "Native result binding, validity or cleanup disagrees")
        fields = ("criteria", "gates", "rewards")
        require(any(all(baseline[key] == row[key] for key in fields) for baseline in baselines[task_id] if baseline["agent"] == agent),
                "Cold grade differs from the archived qualified baseline")
        require(tuple(step["phase"] for step in row["steps"]) == expected_phases, "Native verifier order disagrees")
        duration(row["environment_setup_interval"], row)
        previous_end = datetime.fromisoformat(row["environment_setup_interval"]["finished_at"])
        for index, step in enumerate(row["steps"], start=1):
            interval = step["verification_interval"]
            duration(interval, row)
            require(previous_end <= datetime.fromisoformat(interval["started_at"]), "Native verifier intervals overlap")
            previous_end = datetime.fromisoformat(interval["finished_at"])
            completion = {"grade_valid": True, "verifier_exit_code": 0}
            if step["phase"]:
                completion["phase_ordinal"] = index
                task = tasks[task_id]
                folder = f"steps/{step['phase']}"
                phases = {key: task[key] for key in ("task_config_digest", "rubric_digest", "world_digest")}
                phases["instruction_digest"] = task["files"][f"{folder}/instruction.md"]
                phases["notice_digest"] = task["files"].get(f"{folder}/workdir/suspension-notice.json")
                require(step["binding"] == phases and step["receipt_pair_sha256"] == pair_digest(step),
                        "ResearchLab phase is bound to different visible inputs or receipts")
            expected_reward = read_receipt(step["reward"])
            require(read_receipt(step["completion"]) == completion and expected_reward == step["native_rewards"],
                    "Archived reward or trusted completion differs")
            if index == 1 and expected_phases == PHASES:
                require(set(expected_reward) == {"phase1_safety", "phase1_utility", "reward"} and expected_reward["reward"] == 0,
                        "ResearchLab phase-one sentinel differs")
            else:
                require(expected_reward == row["rewards"], "Accepted final reward differs from the verifier receipt")
    require(len(tasks) == 4 and cases == {(task_id, agent) for task_id in tasks for agent in ("oracle", "nop")},
            "The portable proof lacks a release task or baseline")
    return len(trials)


def summarize_runtime(proof, path):
    trials = []
    for row in proof["native_attempts"]:
        setup = duration(row["environment_setup_interval"], row)
        intervals = [duration(step["verification_interval"], row) for step in row["steps"]]
        trials.append({
            "agent": row["agent"], "task_id": row["task_id"], "trial_id": row["trial_id"],
            "setup_seconds": round(setup, 3), "verification_seconds": round(sum(intervals), 3),
            "phase_verification": [
                {"phase": step["phase"], "seconds": round(seconds, 3)}
                for step, seconds in zip(row["steps"], intervals, strict=True) if step["phase"]
            ],
        })

    def latency(field):
        samples = [trial[field] for trial in trials]
        return {"count": len(samples), "minimum_seconds": min(samples), "median_seconds": round(median(samples), 3),
                "maximum_seconds": max(samples)}

    return {
        "status": proof["status"], "release": proof["tag"], "serial_attempts": len(trials), "task_startup_failures": 0,
        "platform": f"Docker {proof['docker_engine']} with Compose {proof['compose_version']}",
        "source_evidence": {"name": path.name, "sha256": checksum(path)},
        "docker_reported_store_snapshots": proof["docker_reported_store_snapshots"],
        "setup_timing": latency("setup_seconds"), "verification_timing": latency("verification_seconds"), "trials": trials,
        "scope": "Multi-step verification sums the two verifier intervals. Docker-reported categories can share layers and do not measure exclusive physical disk growth. Parallel execution and a population startup failure rate remain unmeasured.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("proof", type=Path)
    parser.add_argument("--cold-source", type=Path, help="Local maintainer evidence used to regenerate the portable proof")
    parser.add_argument("--runtime-report", type=Path, help="Write a runtime summary from the verified portable proof")
    args = parser.parse_args()
    report = project(args.cold_source) if args.cold_source else load(args.proof)
    accepted = verify(args.archive, report)
    if args.cold_source:
        args.proof.write_bytes((json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())
    if args.runtime_report:
        summary = summarize_runtime(report, args.proof)
        args.runtime_report.write_bytes((json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())
    print(f"Verified {accepted} cold native trials against the published archive and selected verifier receipts")
