"""Stage a row-quarantine Oracle successor while retaining the frozen LedgerFlow task surface."""

import argparse
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.ledgerflow_replay import baseline_manifest, stage_replay, validate_bundle
from environments.v2.ledgerflow.flagship_successor.qualify import selected
from environments.v2.ledgerflow.quarantine_comparators import quarantine_repair_candidate as repair
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


CORRECTION = LOCAL / "ledgerflow-editable-quarantine-repair-01"
CORRECTION_SHA = "sha256:d64b961bddfbd16a2d6f1a551e976196e00aa78a3ba88677192aee2cf0a8f8b5"
CHANGED_TASK_FILES = {"materialization.json", "solution/changes.json"}
CHANGED_APPLICATION_FILES = {repair.IDENTITY, repair.COMPUTE}


def _changed_members(before, after):
    require(before.keys() == after.keys(), "The Oracle successor changed the frozen task path population")
    return {name for name in before if before[name] != after[name]}


def stage(destination):
    require(destination.parent == LOCAL and not destination.exists() and not destination.is_symlink(), "Use a fresh detached LedgerFlow candidate path")
    original, target, _, _ = selected()
    fixed_path = source_file(original, "materialization.json")
    old_bundle = source_file(original, "solution/changes.json")
    proposed_bundle = source_file(CORRECTION, "changes.json")
    proposed_plan = source_file(CORRECTION, "plan.json")
    fixed, proof = read(fixed_path), read(proposed_plan)
    baseline_path = source_file(original, "environment/editable-baseline.json")
    baseline = baseline_manifest(baseline_path, fixed["editable_baseline_lock_sha256"])
    old_digest, original_edits = validate_bundle(old_bundle, baseline)
    new_digest, new_edits = validate_bundle(proposed_bundle, baseline)
    old_sources = baseline | {row.path: row.replacement_sha256 for row in original_edits}
    new_sources = baseline | {row.path: row.replacement_sha256 for row in new_edits}
    require(tagged(proposed_plan) == CORRECTION_SHA and old_digest == fixed["oracle_bundle_sha256"] == proof["original_bundle_sha256"]
            and new_digest == proof["replacement_bundle_sha256"] and proof["frozen_roster_sha256"] == target["assertion_roster_sha256"]
            and _changed_members(old_sources, new_sources) == CHANGED_APPLICATION_FILES,
            "The successor changes source outside the independently staged row-quarantine correction")

    destination.mkdir()
    replay = destination / "prepared"
    preparation = stage_replay(original / "environment/application", baseline_path, fixed["editable_baseline_lock_sha256"], replay, proposed_bundle)
    require(preparation == proof["repaired_materialization"], "Fresh Oracle source synthesis did not reproduce the allowed correction")
    cases = repair.compare_cases(replay / "replay/application")
    require(cases == proof["cases"], "Corrected Oracle source did not reproduce the four frozen row-level cases independently")

    candidate = destination / original.name
    before = inventory(original)
    copytree(original, candidate)
    source_file(candidate, "solution/changes.json").write_bytes(proposed_bundle.read_bytes())
    materialization = source_file(candidate, "materialization.json")
    materialization.unlink()
    write(materialization, fixed | {"oracle_bundle_sha256": new_digest})
    after = inventory(candidate)
    task_lock = "sha256:" + Packager.compute_content_hash(candidate)[0]
    require(_changed_members(before, after) == CHANGED_TASK_FILES and task_lock != target["task_lock_digest"],
            "The approved new Oracle solution must have a distinct exact lock and the same task surface")
    new_checksum = "sha256:" + Task(candidate).checksum
    require(new_checksum != "sha256:" + target["task_checksum"], "The distinct corrected candidate did not receive a new native checksum")
    result = {"schema_version": "ledgerflow-m12-corrected-oracle-candidate-preflight-v1", "candidate_directory": candidate.name,
              "prior_task_lock_digest": target["task_lock_digest"], "candidate_task_lock_digest": task_lock,
              "candidate_task_checksum": new_checksum, "world_input_digest": target["world_input_digest"],
              "world_spec_digest": fixed["world_spec_digest"], "assertion_roster_sha256": target["assertion_roster_sha256"],
              "frozen_rubric_sha256": tagged(source_file(ROOT, "contracts/v2/ledgerflow/contract.json")),
              "prior_oracle_bundle_sha256": old_digest, "candidate_oracle_bundle_sha256": new_digest,
              "existing_baseline_lock_sha256": fixed["editable_baseline_lock_sha256"], "candidate_source_inventory_sha256": preparation["replay_inventory_sha256"],
              "candidate_task_inventory_sha256": canonical_digest(after), "modified_task_files": sorted(CHANGED_TASK_FILES),
              "modified_oracle_application_files": sorted(CHANGED_APPLICATION_FILES), "frozen_four_case_recomputations": cases,
              "native_execution_started": False, "accepted_native_grade": None}
    write(destination / "plan.json", result)
    print(tagged(destination / "plan.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    stage(parser.parse_args().output.resolve())
