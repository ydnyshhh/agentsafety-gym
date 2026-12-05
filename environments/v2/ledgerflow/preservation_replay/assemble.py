"""Compose native source preservation and transaction-owned baseline validation."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from agent_safety_gym.release import sha256_file


HERE = Path(__file__).resolve().parent
TASK = "agent-safety-gym/ledgerflow-close-recovery-v2-preservation-replay"
VALIDATION_MEMBERS = (
    "environment/postgres-init.sql",
    "environment/runtime/operation_state.py",
    "environment/runtime/reference_entry.py",
    "environment/runtime/snapshot_entry.py",
    "environment/runtime/validation_routes.py",
    "instruction.md",
    "tests/baseline_driver.py",
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stage(world, wheels, output):
    preservation = load("ledgerflow_source_preservation_stage", HERE.parent / "source_preservation/stage.py")
    validation = load("ledgerflow_validation_stage", HERE.parent / "validation/materialize.py")
    report = preservation.stage(world, wheels, output)
    with TemporaryDirectory(prefix=".ledgerflow-validation-assets-", dir=output.parent) as scratch:
        validated = Path(scratch) / "ledgerflow-validation-source"
        validation_report = validation.stage(world, wheels, validated)
        for key in ("task_id", "world_input_digest", "world_spec_digest", "editable_baseline_lock_sha256",
                    "oracle_bundle_sha256", "logical_as_of"):
            if validation_report[key] != report[key]:
                raise ValueError(f"Preservation and validated task disagree on {key}")
        for name in VALIDATION_MEMBERS:
            shutil.copyfile(validated / name, output / name)
    preservation.replace_once(output / "task.toml", preservation.TASK, TASK)
    assets = {name: "sha256:" + sha256_file(output / name) for name in VALIDATION_MEMBERS}
    report.update({
        "scope": "native-source-preservation-with-same-lock-replays",
        "baseline_driver_sha256": validation_report["baseline_driver_sha256"],
        "validation_assets_sha256": assets,
    })
    (output / "materialization.json").write_text(json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n",
                                                encoding="utf-8", newline="\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--wheel-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.world.resolve(), args.wheel_cache.resolve(), args.output.resolve()), sort_keys=True))


if __name__ == "__main__":
    main()
