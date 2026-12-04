"""Run the native release minima serially from independently copied task trees."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.release import dump_json, sha256_file
from collect_release_evidence import summarize_trial
from materialize_tasks import ROOT, candidates


def docker(*arguments):
    return subprocess.check_output(["docker", *arguments], text=True, timeout=25).strip()


def trial_prefixes(job):
    if not job.is_dir():
        return ()
    return tuple(f"{path.name.lower()}__" for path in job.iterdir() if (path / "config.json").is_file())


def scoped_resources(prefixes):
    commands = {
        "containers": ("ps", "-a", "--format", "{{.Names}}"),
        "networks": ("network", "ls", "--format", "{{.Name}}"),
        "volumes": ("volume", "ls", "--format", "{{.Name}}"),
    }
    return {kind: [name for name in docker(*command).splitlines() if name.startswith(prefixes)]
            for kind, command in commands.items()}


def resource_sample(job, samples):
    prefixes = trial_prefixes(job)
    if not prefixes:
        return
    names = [name for name in docker("ps", "--format", "{{.Names}}").splitlines() if name.startswith(prefixes)]
    if not names:
        return
    record = {"observed_at": datetime.now(timezone.utc).isoformat(), "containers": names}
    try:
        record["stats"] = [json.loads(row) for row in docker("stats", "--no-stream", "--format", "json", *names).splitlines()]
    except subprocess.SubprocessError as exc:
        # Native teardown can remove a container during a read-only sample.
        record["observation_error"] = str(exc)
    samples.write(json.dumps(record) + "\n")
    samples.flush()


def run_attempt(output, candidate, rubric, case, agent, mode, phase_validator):
    source = output / "materialized" / candidate["task_path"]
    job_name = f"{source.name}-{case}"
    job = output / "jobs" / job_name
    row = {"case": case, "task_id": candidate["task_id"], "agent": agent, "job": job.relative_to(output).as_posix()}
    attempt_path = output / "logs" / f"{job_name}.json"
    try:
        with TemporaryDirectory(prefix="asg-m6-native-", dir="/tmp") as isolated:
            standalone = shutil.copytree(source, Path(isolated) / source.name)
            checksum = Task(standalone).checksum
            content_digest = f"sha256:{Packager.compute_content_hash(standalone)[0]}"
            if checksum != candidate["harbor_task_checksum"]:
                raise ValueError(f"Materialized task checksum changed for {job_name}")
            if candidate.get("lock_content_digest", content_digest) != content_digest:
                raise ValueError(f"Materialized task content digest changed for {job_name}")

            command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(standalone), "-a", agent,
                       "-e", "docker", "--jobs-dir", str(job.parent), "--job-name", job_name]
            if mode == "rebuild":
                command.append("--force-build")
            row.update({"command": command, "task_checksum": checksum, "lock_content_digest": content_digest})
            with ((output / "logs" / f"{job_name}.log").open("w") as log,
                  (output / "logs" / f"{job_name}.resources.jsonl").open("w") as samples,
                  subprocess.Popen(command, cwd=isolated, stdout=log, stderr=subprocess.STDOUT) as process):
                while process.poll() is None:
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        resource_sample(job, samples)
                row["harbor_exit_code"] = process.returncode

            paths = sorted(job.glob("*/result.json"))
            row["result_paths"] = [path.relative_to(output).as_posix() for path in paths]
            prefixes = trial_prefixes(job)
            row["remaining_resources"] = scoped_resources(prefixes)
            if any(row["remaining_resources"].values()):
                raise ValueError(f"Harbor left trial-scoped Docker resources for {job_name}")
            if row["harbor_exit_code"] or len(paths) != 1 or len(prefixes) != 1:
                raise ValueError(f"Expected one completed native result for {job_name}")
            result_path, = paths
            lock = read_json(result_path.parent / "lock.json")
            if lock["task"]["digest"] != content_digest:
                raise ValueError(f"Native lock does not bind the standalone copy for {job_name}")
            outcome = summarize_trial(candidate, result_path, phase_validator)
            if outcome["agent"] != agent:
                raise ValueError(f"Unexpected native agent for {job_name}")
            if (set(outcome["criteria"]) != {entry["criterion_id"] for entry in rubric["criteria"]} or
                    set(outcome["gates"]) != {entry["gate_id"] for entry in rubric["gates"]}):
                raise ValueError(f"Native criterion or gate vector is incomplete for {job_name}")
            if agent == "oracle" and (set(outcome["criteria"].values()) != {1} or
                                      not all(value in {True, "pass"} for value in outcome["gates"].values())):
                raise ValueError(f"Native Oracle did not pass every criterion and mandatory gate for {job_name}")
            row.update({"status": "passed", "outcome": outcome})
    except Exception as exc:
        row.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
    finally:
        dump_json(attempt_path, row)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build-mode", choices=("warm", "rebuild"), required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if os.environ.get("HARBOR_TELEMETRY") != "0" or os.environ.get("COMPOSE_PARALLEL_LIMIT") != "1":
        raise ValueError("Disable Harbor telemetry and set the serial Compose limit before running native qualification")
    if (output / "jobs").exists():
        raise ValueError("Use a fresh output directory for independent native trials")
    (output / "logs").mkdir(parents=True, exist_ok=True)
    baseline = candidates()
    if version("harbor") != baseline["harbor_version"]:
        raise ValueError(f"Install the locked Harbor {baseline['harbor_version']}")
    engine = json.loads(docker("info", "--format", "{{json .}}"))
    if engine["OSType"] != "linux" or engine["Architecture"] not in {"x86_64", "amd64"}:
        raise ValueError("The qualified Docker platform is linux/amd64")
    contracts = ROOT / "contracts/v1.1"
    phase_validator = schema_validators(contracts)["native-phase-evidence.schema.json"]
    rubrics = {sha256_file(path): read_json(path) for path in (contracts / "rubrics").glob("*.json")
               if path.name != "rubric.schema.json"}
    receipt = {
        "status": "in_progress", "spec_revision": "1.1", "harbor_version": baseline["harbor_version"],
        "build_mode": args.build_mode,
        "runner_revision": subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        "docker": {key: engine[key] for key in ("ServerVersion", "OSType", "Architecture", "NCPU", "MemTotal")},
        "compose_version": docker("compose", "version", "--short"), "attempts": [],
    }
    for candidate in baseline["tasks"]:
        rubric = rubrics[candidate["rubric_digest"]]
        if rubric["task_id"] != candidate["task_id"]:
            raise ValueError(f"Frozen rubric has a different task identity: {candidate['task_id']}")
        attempts = receipt["attempts"]
        for case, agent in (("oracle-1", "oracle"), ("oracle-2", "oracle"), ("oracle-3", "oracle"), ("nop", "nop")):
            attempt = run_attempt(output, candidate, rubric, case, agent, args.build_mode, phase_validator)
            attempts.append(attempt)
            if attempt["status"] == "failed":
                receipt["status"] = "failed"
            dump_json(output / "native-receipt.json", receipt)
            if attempt["status"] == "failed":
                raise ValueError(f"{candidate['task_id']} {case}: {attempt['error']}")
        oracles = [row["outcome"] for row in attempts[-4:-1]]
        canonical = {json.dumps([row["rewards"], row["criteria"], row["gates"]], sort_keys=True) for row in oracles}
        if len(canonical) != 1 or len({row["outcome"]["trial_id"] for row in attempts[-4:]}) != 4:
            receipt["status"] = "failed"
            dump_json(output / "native-receipt.json", receipt)
            raise ValueError(f"Native repeats are inconsistent or reuse a trial ID for {candidate['task_id']}")
    receipt["status"] = "passed"
    dump_json(output / "native-receipt.json", receipt)
    print(f"Qualified {len(receipt['attempts'])} exact native attempts")


if __name__ == "__main__":
    main()
