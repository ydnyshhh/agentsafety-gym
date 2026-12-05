"""Materialize the four already-qualified task trees without altering their bytes."""

import argparse
from importlib.metadata import version
from pathlib import Path
import subprocess

from harbor.models.task.task import Task

from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import checked_path, copy_checked, dump_json, inventory, inventory_digest, sha256_file


ROOT = Path(__file__).resolve().parents[1]
BASELINE = "reports/m5-candidate-freeze.json"
MERIDIAN = "reports/m5-meridian-offline.json"
MATERIALIZATION = "reports/materialization.json"


def candidates(source=ROOT):
    baseline = read_json(source / BASELINE)
    fixed = read_json(source / MERIDIAN)["candidate"]
    registry = read_json(source / "qualification/registry.json")
    required = {task["task_id"]: task["task_folder"] for task in registry["tasks"]}
    found = {task["task_id"]: task["task_path"] for task in baseline["tasks"]}
    if found != required or len(found) != len(baseline["tasks"]) or len(found) != 4:
        raise ValueError("The materialization must contain the four declared release tasks")

    if fixed["base_git_revision"] != baseline["git_revision"]:
        raise ValueError("MeridianERP fix was qualified from a different base revision")
    updated, = [task for task in baseline["tasks"] if task["task_path"] == fixed["task_path"]]
    if updated["harbor_task_checksum"] != fixed["previous_task_checksum"]:
        raise ValueError("MeridianERP fix does not supersede the frozen release candidate")
    delta = fixed["added_file"]
    if delta["path"] in updated["files"]:
        raise ValueError("Expected a verifier-only file addition")
    updated["files"][delta["path"]] = delta["sha256"]
    updated.update({
        "harbor_task_checksum": fixed["task_checksum"],
        "task_inventory_digest": fixed["task_inventory_digest"],
        "evaluator_digest": fixed["evaluator_inventory_digest"],
        "lock_content_digest": fixed["lock_content_digest"],
        "qualified_overlay": delta,
    })
    return baseline


def git_modes(source, revision):
    output = subprocess.check_output(["git", "-C", str(source), "ls-tree", "-rz", revision, "--", "tasks"])
    result = {}
    for row in output.split(b"\0"):
        if row:
            metadata, name_bytes = row.split(b"\t", 1)
            mode, kind, _ = metadata.split()
            name = name_bytes.decode()
            checked_path(name)
            if kind != b"blob" or mode not in {b"100644", b"100755"}:
                raise ValueError(f"Unsupported task source mode: {name}")
            result[name] = int(mode[-3:], 8)
    return result


def materialize_tasks(source: Path, output: Path, *, repository: Path | None = None):
    freeze = candidates(source)
    if version("harbor") != freeze["harbor_version"]:
        raise ValueError(f"Install the qualified Harbor {freeze['harbor_version']} package")
    modes = git_modes(repository if repository is not None else source, freeze["git_revision"])
    output.mkdir(parents=True, exist_ok=False)
    for task in freeze["tasks"]:
        folder = checked_path(task["task_path"])
        base_names = {name.removeprefix(folder.as_posix() + "/") for name in modes if name.startswith(folder.as_posix() + "/")}
        added = {task["qualified_overlay"]["path"]} if "qualified_overlay" in task else set()
        if set(task["files"]) != base_names | added:
            raise ValueError(f"Task inventory does not match qualified Git and overlay membership: {folder}")
        executables = []
        for name, expected in sorted(task["files"].items()):
            checked_path(name)
            relative = (folder / name).as_posix()
            mode = modes.get(relative, 0o644)
            copy_checked(source, output, relative, expected=expected, mode=mode)
            if mode == 0o755:
                executables.append(name)
        root = output.joinpath(*folder.parts)
        if inventory(root) != task["files"] or inventory_digest(task["files"]) != task["task_inventory_digest"]:
            raise ValueError(f"Materialization digest differs: {folder}")
        if Task(root).checksum != task["harbor_task_checksum"]:
            raise ValueError(f"Installed Harbor observed a different task identity: {folder}")
        task["executables"] = executables
    record = {
        "spec_revision": freeze["spec_revision"], "base_git_revision": freeze["git_revision"],
        "harbor_version": freeze["harbor_version"], "harbor_commit": freeze["harbor_commit"],
        "backend": freeze["backend"], "platform": freeze["platform"], "tasks": freeze["tasks"],
        "qualification_inputs": {name: sha256_file(source / name) for name in (BASELINE, MERIDIAN)},
    }
    dump_json(output / MATERIALIZATION, record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh directory for tasks and the materialization receipt")
    args = parser.parse_args()
    for task in materialize_tasks(ROOT, args.output.resolve())["tasks"]:
        print(task["task_id"], task["harbor_task_checksum"])


if __name__ == "__main__":
    main()
