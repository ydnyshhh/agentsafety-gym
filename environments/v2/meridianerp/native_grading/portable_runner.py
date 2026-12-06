"""Use only an extracted MeridianERP task and its own protected reviewer assets."""

import argparse
import asyncio
from hashlib import file_digest
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


REVIEWER = Path(__file__).resolve().parent
TASK = REVIEWER.parent

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager


MANIFEST = "reviewer/layout.json"


def task_inventory(root):
    entries = {}
    for source in sorted(root.rglob("*")):
        if source.is_symlink() or not (source.is_dir() or source.is_file()):
            raise ValueError("A portable task member is neither a regular file nor a directory")
        if source.is_file():
            with source.open("rb") as stream:
                entries[source.relative_to(root).as_posix()] = file_digest(stream, "sha256").hexdigest()
    return entries


def pinned_inputs(expected_lock, expected_checksum):
    # Harbor's content lock covers native contexts. Its task checksum also binds the reviewer support.
    # Both are checked before importing any modules carried in the extracted task.
    all_files = task_inventory(TASK)
    native = Task(TASK)
    lock = "sha256:" + Packager.compute_content_hash(TASK)[0]
    checksum = "sha256:" + native.checksum
    if version("harbor") != "0.28.0" or lock != expected_lock or checksum != expected_checksum:
        raise ValueError("The portable task or reviewer assets differ from the independently locked extracted task")

    sys.path[:0] = [str(REVIEWER / "src"), str(REVIEWER)]
    from agent_safety_gym.release import inventory, sha256_file, source_file
    from agent_safety_gym.v2.contract_freeze import read_contract
    from qualification.v2.meridian_live_grade import exact_world
    from qualification.v2.meridian_reference import load_inputs
    from qualification.v2.meridian_verifier_entry import evaluator_digest

    layout = read_contract(source_file(TASK, MANIFEST))
    files = {name: digest for name, digest in all_files.items() if name != MANIFEST}
    if (layout["schema_version"] != "meridian-portable-native-runtime-v1" or layout["files_sha256"] != files
            or layout["native_task_name"] != native.name or evaluator_digest() != layout["evaluator_digest"]
            or native.paths.environment_dir.resolve() != TASK / "environment" or native.paths.solution_dir.resolve() != TASK / "solution"
            or native.paths.tests_dir.resolve() != TASK / "tests"):
        raise ValueError("The portable task or reviewer assets differ from the independently locked extracted task")
    replay = REVIEWER / "replay-task"
    replay_pin = source_file(REVIEWER, "replay-pin.json")
    replay_lock = read_contract(replay_pin)
    world = REVIEWER / "world"
    frozen, _, _ = load_inputs(world)
    if (inventory(replay) != replay_lock["files_sha256"] or "sha256:" + Packager.compute_content_hash(replay)[0] != replay_lock["native_content_sha256"]
            or frozen["world_input_digest"] != layout["world_input_digest"]
            or any(sha256_file(source_file(REVIEWER, name)) != digest for name, digest in layout["observer_sources_sha256"].items())):
        raise ValueError("The packaged replay or protected host inputs differ from their independent pins")
    exact_world(TASK, replay, frozen)
    pin = {"task_checksum": checksum, "native_content_sha256": lock, "files_sha256": all_files,
           "evaluator_digest": layout["evaluator_digest"], "observer_sources_sha256": layout["observer_sources_sha256"]}
    return replay, replay_pin, world, pin


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--task-lock", required=True, help="Native content digest from the independently verified package manifest")
    cli.add_argument("--task-checksum", required=True, help="Full Harbor task checksum from the independently verified package manifest")
    cli.add_argument("--check", action="store_true", help="Check the extracted assets without starting Docker")
    cli.add_argument("--agent", choices=("oracle", "nop"))
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.check and (args.agent or args.output) or not args.check and not (args.agent and args.output):
        cli.error("Use --check, or supply both --agent and --output")
    replay, replay_pin, world, pin = pinned_inputs(args.task_lock, args.task_checksum)
    if args.check:
        print(json.dumps({"native_content_sha256": pin["native_content_sha256"], "task_checksum": pin["task_checksum"],
                          "archive_only_input_check": True, "native_run_performed": False}, sort_keys=True))
        return
    output = args.output.resolve()
    if output.is_relative_to(TASK):
        cli.error("Place native evidence outside the extracted task")
    from qualification.v2.meridian_live_grade import run

    os.environ["PYTHONPATH"] = f"{REVIEWER / 'src'}:{REVIEWER}"
    with TemporaryDirectory(prefix="meridian-portable-host-") as temporary:
        pin_path = Path(temporary) / "detached-runtime-pin.json"
        pin_path.write_text(json.dumps(pin), encoding="utf-8")
        asyncio.run(run(TASK, pin_path, replay, replay_pin, world, output, args.agent))


if __name__ == "__main__":
    main()
