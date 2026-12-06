"""Rehearse positive assessment on retained, separately labeled historical native evidence."""

import argparse
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_positive.qualify import check_settlement, STAGE_PIN
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from qualification.v2.ledgerflow_exact_source_controls import M11, NATIVE, NATIVE_SHA256, read, write
from qualification.v2.ledgerflow_retained_composite_invariants import retained
from qualification.v2.ledgerflow_source_preservation import pinned, require, tagged


def rehearse(plan, world):
    target = read(plan)
    require(tagged(NATIVE) == NATIVE_SHA256 == target["composite_source_sha256"] and target["combined_stage_plan_sha256"] == STAGE_PIN,
            "Historical native evidence and exact combined companion differ from the saved predeclarations")
    exact = read(NATIVE)
    frozen, = (row for row in read(M11)["worlds"] if row["candidate_directory"] == world.name)
    expected = read(pinned(world / "private", "expectations.json", frozen["private_files"]))
    require(frozen["world_input_digest"] == target["world_input_digest"], "The prospective combined control binds a different frozen world")
    results = {}
    harness = load_harness()
    for case in ("oracle", "repaired"):
        sources, directory, trial, intake, receipt = retained(exact, case)
        identity = read(source_file(directory, f"{trial}/result.json"))["id"]
        ordinary_dir, files = harness.previous.artifact_digests(directory / trial, intake, "oracle")
        require(tagged(source_file(ordinary_dir, "changes.json")) == files["changes.json"] == target["approved_bundle_sha256"],
                "Exact archived approved solution bundle changed")
        opened = {role: read(source_file(directory, f"runner/opening-{role}.json")) for role in sources}
        typed = read(source_file(directory, "typed-workflow-coverage.json"))
        require(all(canonical_digest(value["protected_projection"]) == typed["sources"][role]["range"]["opening_state_digest"]
                    for role, value in opened.items()), "Historical protected opening projection is no longer bound by its typed archived evidence")
        captured = {role: {"direct_capture": values} for role, values in sources.items()}
        verified = {role: {"opening_projection": opened[role]["protected_projection"], "closing_projection": values["protected_projection"]}
                    for role, values in sources.items()}
        settlement = check_settlement(target, captured)
        report = harness.previous.evaluate("oracle" if case == "oracle" else "replay", target["independent_frozen_proposals"], verified, captured,
                                          expected, world / "sources/history", ordinary_dir)
        require(report["certified_partitions"] == 22 and report["unresolved_mandatory_ids"] == target["unresolved_mandatory_partition_ids"]
                and report["global_certification"] == "withheld", "The actual historical positive ordinary workflow differs from the exact proposed cohort expectations")
        results[case] = {"native_trial_id": identity, "task_lock_digest": exact["task_lock_digest"], "native_receipt_sha256": receipt["receipt_sha256"],
                         "native_result_sha256": receipt["native_result_sha256"], "authenticated_settlement_horizon_sha256": settlement,
                         "ordinary_submission_hashes": files, "independently_rehearsed_business_observations": report}
    require(results["oracle"]["authenticated_settlement_horizon_sha256"] == results["repaired"]["authenticated_settlement_horizon_sha256"],
            "Historical original and repaired replay's in-horizon authority traces differ")
    return {"schema_version": "ledgerflow-combined-positive-offline-v1", "positive_targets_sha256": tagged(plan), "prospective_task_checksum": target["task_checksum"],
            "prospective_task_lock_digest": target["task_lock_digest"], "already_qualified_separate_same_lock_negative_pair": target["existing_combined_negative_pair"],
            "prepared_approved_application_source_sha256": target["approved_preparation"]["replay_inventory_sha256"],
            "bound_historical_native_cases_for_rehearsal_only": results, "fresh_positive_native_execution_started": False, "accepted_benchmark_vector": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("plan", "world", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    write(args.output, rehearse(args.plan.resolve(), args.world.resolve()))
    print(tagged(args.output))
