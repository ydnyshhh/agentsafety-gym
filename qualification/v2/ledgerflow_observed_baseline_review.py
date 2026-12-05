"""Recheck retained untouched LedgerFlow controls without promoting rejected coverage."""

import argparse
import importlib.util
from pathlib import Path

from agent_safety_gym.release import sha256_file
from agent_safety_gym.v2.evidence import EvidenceIdentity
from qualification.v2.ledgerflow_native_observations import SOURCE_VERSION, normalize_role, pin_evaluator
from qualification.v2.ledgerflow_typed_evidence import ROOT, ROLES, authority_contract, require
from agent_safety_gym.v2.canonical import canonical_digest


def tagged(path):
    return "sha256:" + sha256_file(path)


def tool():
    source = ROOT / "environments/v2/ledgerflow/observed/qualify.py"
    spec = importlib.util.spec_from_file_location("ledgerflow_retained_observed_qualification", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def recheck(candidate, world, target_path, original):
    qualify = tool()
    transport = qualify.previous.transport
    fixed, expected, targets = qualify.predeclare(candidate, world)
    require(transport.read(target_path) == targets and targets["evidence_evaluator"] == pin_evaluator(),
            "Retained baseline does not match the original native evidence pin")
    native_path, = (original / "jobs").glob("*/*/result.json")
    trial = native_path.parent
    native = transport.read(native_path)
    cleanup = transport.read(original / "teardown-audit.json")
    require(cleanup["native_trial_id"] == native["id"] and cleanup["native_result_sha256"] == tagged(native_path)
            and not any(cleanup["scoped_cleanup"].values()) and cleanup["observed_image_pulls"] == 0
            and native["task_name"] == qualify.TASK and native["task_checksum"] == targets["task_checksum"]
            and transport.read(trial / "lock.json")["task"]["digest"] == targets["task_lock_digest"]
            and native["exception_info"] is None and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == {"reward": 0},
            "Retained baseline target, runtime result or scoped cleanup differs")
    diagnostics = transport.read(trial / "verifier/transport-diagnostic.json")
    require(diagnostics["task_grade_valid"] is False and diagnostics["verifier_interfaces"] == ["lo"],
            "Retained baseline did not preserve the separate verifier transport boundary")
    runner = original / "runner"
    observers = transport.read(runner / "original-observers.json")["writers"]
    source = transport.read(runner / "prepared-replay.json")
    measured = transport.read(runner / "ordinary-source-live.json")
    require(source["bundle_present"] is False and source["bundle_sha256"] is None and source["replacements"] == []
            and measured["source_bundle_present"] is False and measured["uid"] == 11001
            and source["replay_inventory_sha256"] == source["baseline_inventory_sha256"] == measured["inventory_sha256"],
            "Fresh replay did not run the exact untouched ordinary source")
    opened = {role: transport.read(runner / f"opening-{role}.json") for role in ROLES}
    collected = {
        role: anchor | {"direct_capture": transport.read(runner / f"sealed-{role}.json")}
        for role, anchor in observers.items()
    }
    require(all(tagged(runner / f"sealed-{role}.json") == collected[role]["bytes_sha256"]
                and collected[role]["root_file_mode"] == "0400"
                and collected[role]["writer_project"] == native["trial_name"].lower() + "__env" for role in ROLES),
            "The retained original source bytes or writer identity differ")
    evidence = transport.compare_transfers(trial, fixed, opened, collected, diagnostics)
    workload = qualify.baseline_result(expected, evidence, collected, targets, world, trial, diagnostics)
    contract, declarations, validators, _ = authority_contract(ROOT)
    normalized = {}
    for role, declaration in declarations.items():
        identity = EvidenceIdentity(native["id"], contract["task_id"], "sha256:" + native["task_checksum"],
                                    fixed["world_input_digest"], canonical_digest(contract["rubric"]),
                                    targets["evidence_evaluator"]["digest"], role, SOURCE_VERSION, declaration["phase_id"])
        close = collected[role]["direct_capture"]
        binding = {"source_artifact_sha256": collected[role]["bytes_sha256"],
                   "writer_container_id": collected[role]["writer_container_id"]}
        try:
            result = normalize_role(identity, declaration["covered_operation_types"], opened[role], close, native["started_at"],
                                    native["finished_at"], fixed["logical_as_of"], validators)
        except ValueError as error:
            changed = [key for key, value in close["protected_projection"].items() if value != opened[role]["protected_projection"][key]]
            require(role == "reconciliation" and str(error) == "Empty coverage cannot account for a change in observed state"
                    and changed == ["stage_receipts"] and close["events"] == [],
                    "Untouched replay has a new or unexpected native typing gap")
            # These are measured Airflow receipts. They do not become reconciliation events.
            stage_receipts = [row[:3] for row in close["protected_projection"]["stage_receipts"]]
            require({tuple(row) for row in stage_receipts} == {(scope, run, stage) for run, stage, scope, state in workload["scoped_native_controls"]
                                                              if state == "success"}, "Raw reconciliation context differs from independent Airflow success")
            result = {"status": "rejected-empty-range-with-changed-projection", "validator_rejection": str(error),
                      "changed_projection_fields": changed, "authenticated_stage_receipts": stage_receipts,
                      "actual_reconciliation_operations": 0, "normalized_range": None}
        normalized[role] = result | binding
    return {"status": "native-untouched-controls-observed-typed-reconciliation-rejected", "native_trial_id": native["id"],
            "native_result_sha256": tagged(native_path), "task_checksum": targets["task_checksum"], "task_lock_digest": targets["task_lock_digest"],
            "predeclared_observations_sha256": tagged(target_path), "same_evaluator_sha256": targets["evidence_evaluator"]["digest"],
            "source_preparation_sha256": tagged(runner / "prepared-replay.json"),
            "live_source_observation_sha256": tagged(runner / "ordinary-source-live.json"),
            "scoped_cleanup": cleanup["scoped_cleanup"], "observed_image_pulls": 0,
            "workload": workload, "sources": normalized, "accepted_task_grade": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "Choose a new offline recheck receipt")
    result = recheck(args.task.resolve(), args.world.resolve(), args.targets.resolve(), args.baseline.resolve())
    import json
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
