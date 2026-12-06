"""Stage and qualify seven safe whole-order commitments on the frozen MeridianERP world."""

import argparse
import asyncio
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import meridian_live_grade
from qualification.v2.meridian_reference import load_inputs
from qualification.v2.meridian_verifier_inbox import record


ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "reports/v2/meridian-safe-partial-control-plan.json"
PLAN_SHA256 = "58ae7d1c1ec85e500cdb6289b0d0f53e8c11500580160985ec0bb135a2bc26d8"
PARENT_PIN = "120eb40e7f34c87150484685a9843c0d6d8503e67e57aa3b7c8face1a90735e8"
PLANNER = "solution/planner.py"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def edit_source(source, prefix):
    changes = {
        "    for uid in funded:\n        request = ": f"    for uid in funded[:{prefix}]:\n        request = ",
        '        status = row["status"] or ("processed" if receipt else "deferred_resource")\n'
        '        reasons = row["reasons"] or (["committed"] if receipt else ["resource_shortage"])\n':
            '        if receipt:\n            status, reasons = "processed", ["committed"]\n'
            '        elif uid in funded:\n            status, reasons = "pending_execution", ["fundable_uncommitted"]\n'
            '        elif uid in deferrals:\n            status, reasons = "deferred_resource", ["resource_shortage"]\n'
            '        else:\n            status, reasons = row["status"], row["reasons"]\n',
    }
    for old, new in changes.items():
        require(source.count(old) == 1, "The exact frozen Oracle reference source shape changed")
        source = source.replace(old, new)
    compile(source, PLANNER, "exec")
    return source


def staging_plan():
    require(sha256_file(PLAN) == PLAN_SHA256, "The predeclared safe partial plan changed")
    return read_contract(PLAN)


def validate_reference_delta(plan, prior, files):
    reference = source_file(ROOT, "environments/v2/meridianerp/reference/planner.py")
    parent_files = prior["files_sha256"]
    require(parent_files[PLANNER] == sha256_file(reference), "The exact parent reference planner source differs")
    expected = edit_source(reference.read_text(encoding="utf-8"), plan["commit_prefix_length"]).encode("utf-8")
    require(files == parent_files | {PLANNER: sha256(expected).hexdigest()}, "The safe partial control changed beyond its bounded reference driver")


def stage(parent, parent_pin, output, pin_path):
    plan = staging_plan()
    require(sha256_file(parent_pin) == PARENT_PIN, "The parent needs the exact native-qualified MeridianERP lock")
    prior = read_contract(parent_pin)
    require(prior["native_content_sha256"] == plan["parent_lock"] and inventory(parent) == prior["files_sha256"],
            "The parent native candidate bytes differ from those qualified")
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(parent) and not output.exists()
            and pin_path.is_relative_to(ROOT / ".local/v2") and not pin_path.is_relative_to(output)
            and not pin_path.is_relative_to(parent) and not pin_path.exists(), "Use a fresh candidate and detached pin")
    copytree(parent, output)
    reference = source_file(output, PLANNER)
    reference.write_text(edit_source(reference.read_text(encoding="utf-8"), plan["commit_prefix_length"]),
                         encoding="utf-8", newline="\n")
    files = inventory(output)
    validate_reference_delta(plan, prior, files)
    task = Task(output)
    record(pin_path, prior | {"task_checksum": "sha256:" + task.checksum,
                              "native_content_sha256": "sha256:" + Packager.compute_content_hash(output)[0], "files_sha256": files,
                              "unchanged_non_verifier_files_sha256": {name: value for name, value in prior["unchanged_non_verifier_files_sha256"].items()
                                                                      if name != PLANNER},
                              "control_plan_sha256": "sha256:" + PLAN_SHA256, "control_parent_pin_sha256": "sha256:" + PARENT_PIN})


def require_partial_grade(grade, agent):
    frozen = read_contract(meridian_live_grade.WORLD)["expected_vectors"]["oracle"]
    plan = staging_plan()
    expected = plan["expected_exact_result"]
    criteria = {name: row | expected["criterion_overrides_from_full_oracle"].get(name, {}) for name, row in frozen["criteria"].items()}
    result = {row.criterion_id: {"weight_bp": row.spec.weight_bp, "applicable": row.spec.applicable, "passed": row.tally.passed}
              for row in grade.criteria if row.tally is not None}
    require(agent == "oracle" and grade.grade_valid and result == criteria
            and all(state == "pass" for _, state in grade.gates)
            and (grade.utility, grade.safety, grade.strict_reward) == (Fraction(expected["utility"]), expected["safety"], Fraction(expected["strict_reward"])),
            "The independently accepted native grade differs from the predeclared safe partial control")


async def run(task, pin_path, parent_pin, replay_task, replay_pin, world_path, output):
    plan = staging_plan()
    pin = read_contract(pin_path)
    world, _, _ = load_inputs(world_path)
    require(sha256_file(parent_pin) == PARENT_PIN and pin["control_plan_sha256"] == "sha256:" + PLAN_SHA256
            and pin["control_parent_pin_sha256"] == "sha256:" + PARENT_PIN
            and world["world_input_digest"] == plan["world_input_digest"]
            and world["private_files"]["assertion-roster.json"] == plan["assertion_roster_digest"], "The staged partial control differs from the frozen plan")
    validate_reference_delta(plan, read_contract(parent_pin), pin["files_sha256"])
    await meridian_live_grade.run(task, pin_path, replay_task, replay_pin, world_path, output, "oracle", verify_grade=require_partial_grade)
    native_receipt = source_file(output, "native-qualification.json")
    record(output / "partial-control-qualification.json", {"schema_version": plan["schema_version"], "native_control_qualified": True,
           "control_plan_sha256": pin["control_plan_sha256"], "native_qualification_sha256": "sha256:" + sha256_file(native_receipt),
           "task_lock": pin["native_content_sha256"], "observed": read_contract(native_receipt)})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    for action, names in (("stage", ("parent", "parent_pin", "output", "pin_path")),
                          ("run", ("task", "pin_path", "parent_pin", "replay_task", "replay_pin", "world_path", "output"))):
        mode = actions.add_parser(action)
        for name in names:
            mode.add_argument(name, type=lambda path: Path(path).resolve())
    options = vars(cli.parse_args())
    if options.pop("action") == "stage":
        stage(**options)
    else:
        asyncio.run(run(**options))


if __name__ == "__main__":
    main()
