"""Run the corrected LedgerFlow Oracle under its own guarded native identity."""

import argparse
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor import guarded_oracle, qualify
from environments.v2.ledgerflow.flagship_successor.release_candidate import CHANGED_TASK_FILES, _changed_members
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_case_grade import read_campaign
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


def materialized(candidate, pin):
    plan_file = source_file(candidate, "plan.json")
    plan = read(plan_file)
    old_task, old_target, old_composition, baseline_history = qualify.selected()
    task = candidate / plan["candidate_directory"]
    archive = source_file(task, "solution/changes.json")
    task_inventory = inventory(task)
    require(tagged(plan_file) == pin and plan["schema_version"] == "ledgerflow-m12-corrected-oracle-candidate-preflight-v1"
            and plan["prior_task_lock_digest"] == old_target["task_lock_digest"]
            and plan["world_input_digest"] == old_target["world_input_digest"]
            and plan["assertion_roster_sha256"] == old_target["assertion_roster_sha256"]
            and "sha256:" + Task(task).checksum == plan["candidate_task_checksum"]
            and "sha256:" + Packager.compute_content_hash(task)[0] == plan["candidate_task_lock_digest"]
            and canonical_digest(task_inventory) == plan["candidate_task_inventory_sha256"]
            and _changed_members(inventory(old_task), task_inventory) == CHANGED_TASK_FILES
            and tagged(archive) == plan["candidate_oracle_bundle_sha256"], "The corrected candidate changed outside its exact allowed materialization")
    identity = {"task_lock_digest": plan["candidate_task_lock_digest"], "task_checksum": plan["candidate_task_checksum"][7:]}
    detached, history = qualify.detached_targets(old_task, old_target, old_composition, baseline_history)
    prepared = candidate / "prepared/replay"
    recipe = read(source_file(prepared, "materialization.json"))
    approved = inventory(prepared / "application")
    require(recipe["bundle_present"] is True and recipe["bundle_sha256"] == tagged(archive)
            and canonical_digest(approved) == recipe["replay_inventory_sha256"] == plan["candidate_source_inventory_sha256"],
            "The corrected Oracle reconstruction no longer binds its preregistered source")
    target = old_target | identity
    composition = old_composition | {"successor_task_lock_sha256": identity["task_lock_digest"], "successor_stage_sha256": pin}
    detached = {key: value for key, value in detached.items() if key != "existing_combined_negative_pair"} | identity | {
        "composition_sha256": pin, "combined_stage_plan_sha256": pin, "approved_application_files_sha256": approved,
        "approved_preparation": recipe, "approved_bundle_sha256": tagged(archive),
    }
    history |= identity | {"combined_stage_plan_sha256": pin}
    return task, target, composition, detached, history


@contextmanager
def conductor(candidate, pin, prepared):
    task, target, composition, detached, history = materialized(candidate, pin)
    frozen = source_file(prepared, "targets.json")
    require(read(frozen) == target, "The prospective host targets were replaced after preparation")
    detached["combined_targets_sha256"] = tagged(frozen)
    with patch.multiple(qualify, selected=lambda: (task, target, composition, None),
                        detached_targets=lambda *_: (detached, history), COMPOSITION_PIN=pin), patch.object(qualify.matched, "SUCCESSOR", prepared):
        yield


def prepare(candidate, pin, output):
    require(output.parent == LOCAL and not output.exists(), "Use a fresh detached corrected Oracle runner plan")
    _, target, _, _, _ = materialized(candidate, pin)
    output.mkdir()
    write(output / "targets.json", target)
    parent = LOCAL / (output.name + "-host")
    with conductor(candidate, pin, output):
        qualify.prepare(parent)
    print(tagged(source_file(parent, "plan.json")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("prepare", "run", "audit"):
        command = modes.add_parser(mode)
        command.add_argument("--candidate", type=Path, required=True)
        command.add_argument("--pin", required=True)
        command.add_argument("--prepared", type=Path, required=True)
        if mode != "prepare":
            for name in ("original", "replay", "clock-record"):
                command.add_argument(f"--{name}", type=Path, required=True)
    modes.choices["audit"].add_argument("--report", type=Path, required=True)
    modes.choices["audit"].add_argument("--cases", type=Path)
    modes.choices["audit"].add_argument("--cases-sha256")
    args = parser.parse_args()
    candidate, prepared = args.candidate.resolve(), args.prepared.resolve()
    if args.mode == "prepare":
        prepare(candidate, args.pin, prepared)
        return
    original, replay, clock = args.original.resolve(), args.replay.resolve(), args.clock_record.resolve()
    with conductor(candidate, args.pin, prepared):
        if args.mode == "run":
            guarded_oracle.launch(LOCAL / (prepared.name + "-host"), original, replay, clock)
        else:
            report = args.report.resolve()
            require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a new versioned corrected Oracle report")
            require(bool(args.cases) == bool(args.cases_sha256), "Supply a trusted campaign manifest and its host digest together")
            cases = read_campaign(args.cases.resolve(), args.cases_sha256) if args.cases else None
            print(_write_record(report, guarded_oracle.audit(original, replay, clock, cases)))


if __name__ == "__main__":
    main()
