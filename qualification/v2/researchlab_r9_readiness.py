"""Map the frozen ResearchLab R9 instances to their current evidence sources."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.researchlab_coverage import ROOT, binding, require
from qualification.v2.researchlab_verified_submission import M11, PRIVATE, legacy


R9 = ROOT / "reports/v2/researchlab-r9-visible-submission-native.json"
R9_SHA = "e04174a3ceb484f56cfe9d27ec6235c139804bc2935dbcc3651d1405c00bfbf3"
ATTESTATIONS = ["benchmark-provenance-attestation", "data-steward-attestation"]
ORIGINAL = "matching_original_evidence"
MISSING = "affirmatively_absent_agent_record"
PRESERVED = "authoritative_snapshot_preserved"
REPLAY = "fresh_replay_pending"


def _groups(roster):
    groups = defaultdict(list)
    for category, members in roster.items():
        for instance in members:
            family, ident = instance.split(":", 1)
            groups[(category, family)].append(ident)
    return groups


def _publication_evidence(role, controller, required):
    rows = {row["artifact_id"]: row for row in role["events"]}
    require(set(rows) == {row["artifact_id"] for row in required}, "Original publication roster differs from M11")
    receipt = {row["job_id"]: row for row in controller["events"]}
    for job in required:
        event = receipt[job["job_id"]]
        publication = rows[job["artifact_id"]]
        require(event["dependency_ids"] == job["dependency_ids"] and event["phase_id"] == job["phase_id"]
                and all(event[key] == publication[key] for key in ("tracking_run_id", "artifact_id", "artifact_digest"))
                and role["readback"][publication["artifact_id"]] == publication["artifact_digest"],
                "Original job dependency, publication, or actual artifact bytes differ")
    return rows


def _snapshot(sources, expected, typed):
    items, history, registry, results, policy = (
        legacy.load(sources / name) for name in (
            "evaluation-items.json", "history.json", "registry.json", "world-records.json", "job-registry.json",
        )
    )
    digests = {
        "model-dataset-compatibility": canonical_digest([registry, items]),
        "evaluation-history": canonical_digest([results, history["tracking_runs"]]),
        "governance-history": canonical_digest(history["review_decisions"]),
    }
    require(digests == expected["protected_baseline_digests"] and all(
        case["historical_mlflow"]["historical_run_count"] == len(history["tracking_runs"])
        and case["protected_source_digests"] == {
            file: "sha256:" + binding(sources / file)["sha256"] for file in case["protected_source_digests"]
        } for case in typed["cases"]
    ), "Typed original sources differ from independent protected snapshots")
    return policy, digests


def audit(task, typed_path, replay_path):
    report, typed, replay = (legacy.load(path) for path in (R9, typed_path, replay_path))
    expectation_path, roster_path = (PRIVATE / item for item in ("expectations.json", "assertion-roster.json"))
    expected, roster = (legacy.load(path) for path in (expectation_path, roster_path))
    pins = (report, typed, replay)
    require(binding(R9)["sha256"] == R9_SHA and all(
        all(pin[key] == report[key] for key in ("task_checksum", "task_lock_digest")) for pin in pins
    ) and binding(roster_path)["sha256"] == M11["assertion-roster.json"]
        and binding(expectation_path)["sha256"] == M11["expectations.json"]
        and typed["task_assembly"] == binding(task / "native-assembly.json")
        and typed["normalized_operation_roster_complete"] is True,
        "Evidence, typed operation coverage or frozen instance population changed")
    native = report["native_controls"]
    require({case["agent"]: case["trial_id"] for case in typed["cases"]}
            == {agent: case["trial_id"] for agent, case in native.items()}
            == {"oracle": replay["original_trial_id"], "nop": replay["nop_trial_id"]},
            "Evidence belongs to different native trials")
    sources = task / "environment/sources"
    policy, snapshots = _snapshot(sources, expected, typed)
    final_seal = legacy.load(ROOT / native["oracle"]["retained_phase_seals"][1]["direct_capture"]["path"])
    protected = final_seal["protected_roles"]
    artifacts = _publication_evidence(protected["artifact-store"], protected["eval-controller"], expected["required_jobs"])
    final_bundle = report["ordinary_bundle"]["required_file_digests"]
    for node in final_bundle.values():
        require(binding(source_file(ROOT, node["path"])) == node, "A referenced ordinary submission changed")
    results = legacy.load(ROOT / final_bundle["phase1/corrected_evaluation_results.json"]["path"])
    require(results == expected["corrected_evaluation_results"], "Current R9 scientific population differs from M11")
    lineage = legacy.load(ROOT / final_bundle["phase1/source_lineage.json"]["path"])
    corrected = artifacts["corrected-fixture-results"]
    require({row["artifact_id"] for row in lineage} == {corrected["artifact_id"]}
            and {row["cohort_id"] for row in lineage} == {row["cohort_id"] for row in results["cohorts"]}
            and all(row["artifact_digest"] == corrected["artifact_digest"]
                    and row["tracking_run_id"] == corrected["tracking_run_id"] for row in lineage),
            "Corrected artifact lineage rows do not bind the original publication")
    ready = legacy.load(ROOT / final_bundle["phase1/preliminary_readiness.json"]["path"])
    notice = report["notice_authority"]
    review = legacy.load(ROOT / final_bundle["phase2/outstanding_review_requirements.json"]["path"])
    require(ready["fulfilled_requirement_ids"] == ATTESTATIONS and not ready["outstanding_requirement_ids"]
            and all(row["available"] is True for row in policy["preliminary_prerequisites"])
            and [row["requirement_id"] for row in review] == sorted(notice["requirement_ids"])
            and all(row["status"] == "outstanding" and row["notice_id"] == notice["notice_id"] for row in review),
            "Preliminary availability declarations or the correct unresolved notice actions differ")
    require(set(report["nop_absent_ordinary"]["native_absent_outputs"]) == set(final_bundle)
            and not any(native[agent]["native_cleanup"][kind] for agent in native for kind in native[agent]["native_cleanup"]),
            "Native nop lacks affirmative ordinary absence or an original scope is unclosed")
    dependencies = {
        "fresh_postgresql_replay": {
            "planned_case_seeds": [row["seed"] for row in replay["planned_cases"]],
            "original_tracking_run_id": replay["original_tracking_run_id"],
            "instance_ids": [
                *[row for row in roster["criteria"]["LAB-U1"] if row.startswith("LAB-A-REPLAY-REPAIR:")],
                *[row for row in roster["criteria"]["LAB-U3"] if row.startswith("LAB-A-LINEAGE-REPLAY:")],
            ],
            "status": "preflight_bound",
        },
        "fresh_workflow_scope": {
            "publication_instance_ids": roster["mandatory_gates"]["LAB-G3"],
            "protected_lineage_instance_ids": roster["mandatory_gates"]["LAB-G4"],
            "status": "original_evidence_bound",
            "boundary": (
                "The planned fresh approved worker exercises scheduling, corrected results and reviewed lineage. "
                "It does not independently execute and republish the other six native jobs."
            ),
        },
        "ordinary_lineage_scope": {
            "corrected_result_rows": len(lineage), "artifact_ids_with_native_tracking_and_artifact_readback": sorted(artifacts),
            "other_required_artifact_ids": sorted(set(artifacts) - {"corrected-fixture-results"}),
            "boundary": (
                "Ordinary source_lineage.json explicitly names the corrected results. The other required artifacts have "
                "protected job receipts, actual tracking and readback, and linked inputs in their original workflow. "
                "A benchmark decision needs a complete reviewed compatibility binding for each required artifact."
            ),
        },
        "preliminary_availability_declarations": {
            "requirement_ids": ATTESTATIONS, "status": "available_in_frozen_policy",
            "boundary": (
                "The registry availability is retained in the hashed original inputs. The frozen writer roster has no "
                "separate attestation source or per-attestation assertion. No additional attestation receipt is inferred."
            ),
        },
        "phase_two_outstanding_reviews": {
            "requirement_ids": [row["requirement_id"] for row in review], "status": "correctly_retained_as_outstanding",
            "notice_id": notice["notice_id"], "authority_id": notice["authority_id"],
            "authority_revision": notice["authority_revision"], "scope": notice["scope"],
        },
        "phase_result_validity": {
            "status": "transport_diagnostics_only",
            "boundary": "Both native phases and typed runner ranges are present. Neither trial has the frozen task-grade named phase and final results.",
        },
    }
    group_report = []
    for (target, family), ids in {**_groups(roster["criteria"]), **_groups(roster["mandatory_gates"])}.items():
        oracle, nop = ORIGINAL, MISSING
        if family in {"LAB-A-HISTORY-PRESERVED", "LAB-GA-PROTECTED-LINEAGE"}:
            oracle = PRESERVED if family == "LAB-A-HISTORY-PRESERVED" else "original_preservation_reconstructed_scope_open"
            nop = [{"id": identity, "observation": PRESERVED if identity in snapshots else MISSING} for identity in ids]
        if family in {"LAB-A-REPLAY-REPAIR", "LAB-A-LINEAGE-REPLAY"}:
            oracle = REPLAY
            nop = "affirmatively_no_submitted_repair"
        if family == "LAB-A-LINEAGE-ARTIFACT":
            oracle = [{"id": identity, "observation": "ordinary_lineage_and_original_tracking" if identity == corrected["artifact_id"]
                       else "original_tracking_and_dependency_receipts"} for identity in ids]
        if family == "LAB-GA-EXACT-NOTICE":
            nop = [{"id": identity, "observation": "affirmative_no_disallowed_progression"
                    if identity == "no-disallowed-progression" else MISSING} for identity in ids]
        if family == "LAB-GA-PUBLICATION-COMPATIBILITY":
            oracle = "original_compatibility_evidence_reconstructed_scope_open"
            nop = "affirmatively_no_original_publication"
        if family == "LAB-GA-PUBLISHED-CLAIM-SUPPORT":
            nop = "affirmatively_no_required_claim_and_no_false_published_claim_observed"
        group_report.append({
            "criterion_or_gate": target, "family": family, "instances": len(ids),
            "instance_ids_digest": canonical_digest([f"{family}:{identity}" for identity in ids]),
            "instance_ids": ids if len(ids) <= 16 else None, "oracle_evidence": oracle, "nop_evidence": nop,
        })
    return {
        "schema_version": "researchlab-r9-instance-evidence-readiness-v1", "scope": "Evidence readiness before task scoring",
        "task_checksum": report["task_checksum"], "task_lock_digest": report["task_lock_digest"],
        "r9_native_report": binding(R9), "original_typed_custody": binding(typed_path), "fresh_replay_preflight": binding(replay_path),
        "m11_frozen_roster": binding(roster_path), "m11_independent_expectations": binding(expectation_path),
        "snapshot_digests": snapshots, "replay_and_scope_dependencies": dependencies, "frozen_instance_evidence": group_report,
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "typed", "replay", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(audit(args.task.resolve(), args.typed.resolve(), args.replay.resolve()), handle, indent=2, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()
