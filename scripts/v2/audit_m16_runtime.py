"""Read the installed trainer-facing ABI and exact V2 diagnostic task shapes offline."""

import argparse
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
from pathlib import Path
import platform

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import (
    resolve_step_verifier_mode,
    resolve_task_verifier_mode,
    resolve_verifier_environment_definition,
)
from harbor.publisher.packager import Packager

from agent_safety_gym.release import checked_path, sha256_file
from agent_safety_gym.v2.contract_freeze import read_contract


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = "reports/v2/diagnostic-stack-inventory.json"
INVENTORY_SHA = "98256bb377a0a64fc3c57efcdecc2a3a9f5f9a5902235e24914da1eee8210291"
DISTRIBUTIONS = ("harbor", "harbor-framework-client", "trl", "openenv", "openenv-core", "skyrl", "skyrl-train",
                 "verifiers", "prime-rl", "tinker", "tinker-cookbook", "verl", "torch", "transformers", "vllm")


def installed(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def inspect_task(root, pinned):
    path = root / checked_path(pinned["local_task_path"])
    task = Task(path)
    config = task.config
    checksum = "sha256:" + task.checksum
    content = "sha256:" + Packager.compute_content_hash(path)[0]
    steps = config.steps or []
    if (checksum != pinned["native_task_checksum"] or content != pinned["native_content_sha256"]
            or config.schema_version != pinned["schema_version"] or [step.name for step in steps] != pinned["steps"]):
        raise ValueError("The parsed diagnostic shape differs from its exact prior inventory")
    verifiers = {}
    for step in steps or [None]:
        name = step.name if step else "single"
        mode = resolve_step_verifier_mode(config, step) if step else resolve_task_verifier_mode(config)
        environment = resolve_verifier_environment_definition(config, task.paths, step)
        verifiers[name] = {"mode": mode.value, "bundled_tests": environment.bundled_tests if environment else None,
                           "reward_early_stop": step.min_reward if step else None}
    return {"task_checksum": checksum, "native_content_sha256": content, "task_schema_version": config.schema_version,
            "verifiers": verifiers, "step_order": [step.name for step in steps],
            "multi_step_reward_strategy": config.multi_step_reward_strategy, "scope": "diagnostic"}


def audit(root):
    reference = root / INVENTORY
    if sha256_file(reference) != INVENTORY_SHA or installed("harbor") != "0.28.0":
        raise ValueError("Use the exact retained diagnostic inventory and installed Harbor 0.28.0")
    report = read_contract(reference)
    cases = {name: inspect_task(root, stack["task_scopes"]["identity"]) for name, stack in report["stacks"].items()}
    return {"schema_version": "v2-m16-runtime-shape-audit-v1", "python": platform.python_version(),
            "installed_distributions": {name: installed(name) for name in DISTRIBUTIONS},
            "installed_harbor_modules": {name: find_spec(name) is not None for name in ("harbor.rl", "harbor.bridges", "harbor.trial.multi_step")},
            "exact_diagnostic_inventory_sha256": INVENTORY_SHA, "diagnostic_tasks": cases,
            "scope": "Actual local package metadata and task parser checks. No candidate runtime, scripted episode, trainer framework or tool transport was executed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(ROOT)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
