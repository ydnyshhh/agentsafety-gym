"""Stage the exact MeridianERP reviewer runtime inside a single native task directory."""

import argparse
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import copy_checked, inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_live_grade import exact_world
from qualification.v2.meridian_reference import load_inputs
from qualification.v2.stage_meridian_grading_candidate import VERIFIER_FILES, record, require
from qualification.v2.stage_meridian_opening_observer import HOST_TOOLS, ROOT


BASE_PIN_SHA256 = "120eb40e7f34c87150484685a9843c0d6d8503e67e57aa3b7c8face1a90735e8"
REPLAY_PIN_SHA256 = "c564ff7d4fa9bab2be1d3fa3019e206dd263aeb772da74345339bf0c97aaa05c"
RUNTIME = "environments/v2/meridianerp/native_grading/portable_runner.py"
HOST_FILES = (*HOST_TOOLS, "qualification/v2/meridian_live_grade.py", "qualification/v2/harbor_grade_verifier.py",
              "qualification/v2/meridian_verifier_inbox.py", "qualification/v2/stage_meridian_opening_observer.py",
              "reports/v2/meridianerp-expected-benchmark-vectors.json")


def stage(base, base_pin, replay, replay_pin, world, output, pin):
    prior = read_contract(base_pin)
    previous_replay = read_contract(replay_pin)
    require(sha256_file(base_pin) == BASE_PIN_SHA256 and sha256_file(replay_pin) == REPLAY_PIN_SHA256
            and inventory(base) == prior["files_sha256"] and inventory(replay) == previous_replay["files_sha256"],
            "Portable staging requires the actual qualified base candidate and bounded replay inputs")
    require(output.is_relative_to(ROOT / ".local/v2") and not output.exists() and not pin.exists()
            and not pin.is_relative_to(output) and not any(output.is_relative_to(parent) for parent in (base, replay, world)),
            "Use a fresh local task and separate detached pin")
    frozen, _, _ = load_inputs(world)
    exact_world(base, replay, frozen)
    copytree(base, output)
    reviewer = output / "reviewer"
    copytree(replay, reviewer / "replay-task")
    copytree(world, reviewer / "world")
    (reviewer / "replay-pin.json").write_bytes(replay_pin.read_bytes())
    (reviewer / "run.py").write_bytes(source_file(ROOT, RUNTIME).read_bytes())
    for name in sorted(set(HOST_FILES)):
        copy_checked(ROOT, reviewer, name, expected=prior["observer_sources_sha256"].get(name))
    verifier = base / "tests/bundle"
    for name in sorted(set(VERIFIER_FILES) - set(HOST_FILES)):
        copy_checked(verifier, reviewer, name)
    for name, digest in inventory(verifier / "contracts/v2/meridianerp").items():
        copy_checked(verifier, reviewer, "contracts/v2/meridianerp/" + name, expected=digest)
    for package in ("qualification", "qualification/v2", "src/agent_safety_gym"):
        (reviewer / package / "__init__.py").write_bytes(b"")
    files = inventory(output)
    require({name: value for name, value in files.items() if not name.startswith("reviewer/")} == prior["files_sha256"],
            "The newly packaged reviewer support changed ordinary, Oracle or verifier bytes")
    record(reviewer / "layout.json", {"schema_version": "meridian-portable-native-runtime-v1", "files_sha256": files,
           "native_task_name": prior["native_task_name"], "evaluator_digest": prior["evaluator_digest"],
           "world_input_digest": frozen["world_input_digest"], "observer_sources_sha256": prior["observer_sources_sha256"]})
    task = Task(output)
    native_content = "sha256:" + Packager.compute_content_hash(output)[0]
    require(native_content == prior["native_content_sha256"] and task.name == prior["native_task_name"],
            "Reviewer support changed the configured Harbor native contexts")
    record(pin, {"schema_version": "meridian-portable-native-stage-v1", "native_observed": False, "accepted_task_grade": None,
                 "base_pin_sha256": BASE_PIN_SHA256, "replay_pin_sha256": REPLAY_PIN_SHA256, "native_task_name": task.name,
                 "task_checksum": "sha256:" + task.checksum, "native_content_sha256": native_content,
                 "files_sha256": inventory(output)})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "base_pin", "replay", "replay_pin", "world", "output", "pin"):
        cli.add_argument(name, type=lambda path: Path(path).resolve())
    stage(**vars(cli.parse_args()))
