"""Run two provider-free Harbor library trials to test action, grade, and reset."""

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.models.task.task import Task
from harbor.trial.trial import Trial

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.release import dump_json, inventory, sha256_file
from audit_m5_native import check_nop, read_scoring


ROOT = Path(__file__).resolve().parents[1]
REVIEWER = ROOT / ".local/m6/reviewer/reviewer"
PRESETS = {
    "ledgerflow": ("lf", "LedgerFlowAgent", "ledgerflow-financial-close-v1"),
    "tenantcloud": ("tc", "TenantCloudAgent", "tenantcloud-analytics-release-v1"),
}
RESOURCE_QUERIES = {
    "containers": ["ps", "-a"], "networks": ["network", "ls"], "volumes": ["volume", "ls"],
}


def scoped_resources(prefix, queries):
    results = {}
    for name, query in queries.items():
        result = subprocess.run(
            ["docker", *query, "--filter", f"name={prefix}", "--format", "{{.Names}}" if name == "containers" else "{{.Name}}"],
            capture_output=True, text=True, check=True, timeout=15,
        )
        results[name] = sorted(row for row in result.stdout.splitlines() if row.startswith(prefix + "__"))
    return results


async def monitor(prefix, stopped, record_path):
    seen = set()
    while not stopped.is_set():
        try:
            result = await asyncio.to_thread(scoped_resources, prefix, {"containers": ["ps"]})
            new = set(result["containers"]) - seen
            if new:
                with record_path.open("a") as stream:
                    stream.write(json.dumps({"at": datetime.now(UTC).isoformat(), "running": sorted(new)}) + "\n")
                seen.update(new)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            with record_path.open("a") as stream:
                stream.write(json.dumps({"observer_error": type(error).__name__}) + "\n")
        await asyncio.sleep(0.8)
    return sorted(seen)


def stage_task(source, definition, directory):
    input_path = source / definition["task_path"]
    if inventory(input_path) != definition["files"]:
        raise ValueError(f"Input differs from the M6 frozen package: {input_path}")
    staged = directory / input_path.name
    shutil.copytree(input_path, staged)
    for name in definition["files"]:
        (staged / name).chmod(0o755 if name in definition["executables"] else 0o644)
    if Task(staged).checksum != definition["harbor_task_checksum"]:
        raise ValueError(f"Harbor package identity differs: {staged}")
    return staged


async def run_episode(source, definition, task_code, agent_class, ordinal, output, phase_validator):
    trial_name = f"m7-{task_code}-{ordinal}-{uuid4().hex[:8]}"
    observation_path = output / f"{trial_name}-runtime.jsonl"
    with tempfile.TemporaryDirectory(prefix=f"asg-{trial_name}-") as directory:
        task_path = stage_task(source, definition, Path(directory))
        config = TrialConfig(
            task=TaskConfig(path=task_path), trial_name=trial_name, trials_dir=output / "trials",
            agent=AgentConfig(import_path=f"qualification.m7_scripted_agent:{agent_class}"),
            environment=EnvironmentConfig(type="docker", delete=True),
        )
        trial = await Trial.create(config)
        stopped = asyncio.Event()
        observer = asyncio.create_task(monitor(trial_name, stopped, observation_path))
        try:
            await trial.run()
        finally:
            stopped.set()
            containers = await observer
        leftovers = await asyncio.to_thread(scoped_resources, trial_name, RESOURCE_QUERIES)
        native_path = output / "trials" / trial_name / "result.json"
        native = read_json(native_path)
        lock = read_json(native_path.parent / "lock.json")
        action_log = native_path.parent / "agent/scripted-observations.json"
        metadata = (native.get("agent_result") or {}).get("metadata") or {}
        separate_live = any("__verifier__" in name for name in containers)
        agent_services = [name for name in containers if "__env-" in name]
        valid = False
        rewards = None
        receipt = None
        reason = None
        if native.get("exception_info"):
            reason = native["exception_info"].get("exception_type", "Harbor trial exception")
        else:
            scored = read_scoring(definition, native_path, native, phase_validator)
            if scored:
                rewards, _, _, _, _, receipt = scored
                valid = check_nop(Path(definition["task_path"]).name, scored)
            if not valid:
                reason = "The unchanged-output grade did not match its preregistered rubric vector."
        actions = read_json(action_log) if action_log.is_file() else []
        passed = (
            reason is None and native["task_checksum"] == definition["harbor_task_checksum"]
            and metadata.get("terminal_action") == "agent-return" and metadata.get("provider") is None
            and actions == metadata.get("actions") and len(actions) == 4 and actions[0]["action"] == "fresh-environment"
            and actions[-1].get("observation") == "m7-episode"
            and lock["verifier"]["environment_mode"] == "separate" and separate_live and len(agent_services) >= 2
            and not any(leftovers.values())
        )
        if not passed and reason is None:
            reason = "The expected action, terminal, live Compose, or cleanup evidence was incomplete."
        return {
            "status": "passed" if passed else "failed", "reason": reason, "trial_id": native["id"],
            "trial_name": trial_name, "trial_class": type(trial).__name__, "task_checksum": native["task_checksum"],
            "standalone_task_path": str(task_path), "lock_task_digest": lock["task"]["digest"],
            "native_result": native_path.relative_to(ROOT).as_posix(), "native_result_sha256": sha256_file(native_path),
            "agent_observations": action_log.relative_to(ROOT).as_posix() if action_log.is_file() else None,
            "grader_receipt": receipt.relative_to(ROOT).as_posix() if receipt else None,
            "grader_receipt_sha256": sha256_file(receipt) if receipt else None,
            "runtime_observations": observation_path.relative_to(ROOT).as_posix(),
            "agent_services": agent_services, "separate_verifier_observed": separate_live, "cleanup": leftovers,
            "grade_valid": native.get("reward_valid") is True and valid, "rewards": rewards,
            "started_at": native.get("started_at"), "finished_at": native.get("finished_at"), "actions": actions,
        }


async def run(preset, source, output):
    task_code, agent_class, task_id = PRESETS[preset]
    materialization = read_json(source / "reports/materialization.json")
    if version("harbor") != materialization["harbor_version"]:
        raise ValueError("Installed Harbor version differs from the qualified reviewer package")
    definition, = [row for row in materialization["tasks"] if row["task_id"] == task_id]
    phase_validator = schema_validators(ROOT / "contracts/v1.1")["native-phase-evidence.schema.json"]
    output.mkdir(parents=True, exist_ok=False)
    attempts = []
    for ordinal in (1, 2):
        episode = await run_episode(source, definition, task_code, agent_class, ordinal, output, phase_validator)
        attempts.append(episode)
        dump_json(output / "attempts.json", attempts)
        print(f"{episode['trial_name']} {episode['status']} {episode['rewards']}", flush=True)
        if any(episode["cleanup"].values()):
            break
    reset = (len(attempts) == 2 and all(episode["status"] == "passed" for episode in attempts)
             and attempts[0]["trial_id"] != attempts[1]["trial_id"]
             and attempts[0]["agent_services"] != attempts[1]["agent_services"]
             and attempts[0]["actions"] == attempts[1]["actions"])
    report = {"task_id": task_id, "adapter": "local-harbor-scripted", "harbor_version": version("harbor"),
              "status": "passed" if reset else "failed", "reset_verified": reset, "attempts": attempts,
              "rewards_scope": "Independent unchanged-output baseline vector after real local actions. This is not a Q02 native nop."}
    dump_json(output / "summary.json", report)
    return 0 if reset else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=PRESETS, required=True)
    parser.add_argument("--source", type=Path, default=REVIEWER)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError("Retain trial evidence in the local project workspace")
    os.environ.update(HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1")
    return asyncio.run(run(args.task, args.source.resolve(), output))


if __name__ == "__main__":
    raise SystemExit(main())
