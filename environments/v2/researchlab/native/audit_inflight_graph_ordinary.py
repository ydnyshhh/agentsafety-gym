"""Independently read reporting and ordinary lineage from live phase enrollment."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES, ResearchLabTrialIdentity
from qualification.v2.researchlab_grading import ARTIFACTS, required_publication_assertions
from qualification.v2.researchlab_lineage_submission_evidence import HANDOFF, JOB_FILES, LINEAGE_FILE, MANIFEST, cite_lineage
from qualification.v2.researchlab_native_ordinary import read_completed_ordinary
from qualification.v2.researchlab_native_revision_grade import bind_revision
from qualification.v2.researchlab_ordinary_enrollment import admit_agent_end_capture, full_ordinary_names
from qualification.v2.researchlab_ordinary_enrollment_readback import _oracle_lineage
from qualification.v2.researchlab_original_grading import derive_preliminary_status, original_review_assertions
from qualification.v2.researchlab_replay_grade import OrdinaryLineage
import audit_inflight_graph as graph_audit
import audit_inflight_graph_lineage as lineage_audit
import inflight_reconstruction as graph


def native_inputs(attempt, digest):
    verified = graph_audit.audit(attempt, digest)
    read, held = graph.read, graph_audit.held
    native = held(verified["native_original"])
    outer = read(held(verified["detached_qualification"]))
    launch = read(held(outer["graph_launch"]))
    ordinary = read(held(launch["original_plan"]))
    admission = read(held(ordinary["reference_admission"]))
    specification = read(held(admission["native_preflight"]))["specification"]
    seed = read(held(verified["live_seed"]))
    custody = outer["ordinary_phase_custody"]
    identity_doc = custody["identity"]
    identity = ResearchLabTrialIdentity(**(identity_doc | {"coverage": CoverageIdentity(**identity_doc["coverage"])}))
    host = attempt / "runner"
    boundary = read(source_file(host, "observation.json"))["ordinary_boundary"]
    graph.expect(identity.trial_id == seed["original_trial_id"] == outer["original_trial"]["id"]
                 and identity.coverage.task_checksum == seed["task_checksum"]
                 and identity.coverage.source_lock_digest == seed["task_lock_digest"]
                 and identity.coverage.assertion_roster_digest == seed["assertion_roster_digest"]
                 and identity.coverage.world_digest == seed["world_digest"] == specification["world_digest"]
                 and custody["main_container_id"] == boundary["ordinary_container_id"]
                 and launch["full_ordinary_capture"]["phase_files"] == {phase: list(files) for phase, files in full_ordinary_names().items()},
                 "The ordinary evidence does not belong to the freshly bound native trial and frozen roster")
    _, _, _, templates, fixture, _, _, _ = graph.frozen_inputs(launch["case_pin"])
    pins = launch["case_pin"]["source_files"]
    expected = read(held(fixture[3]))
    phases, files = read_completed_ordinary(native.parent, attempt / "ordinary-capture", host, identity, pins,
                                            custody["which_phases"], custody["main_container_id"])
    no_work = not phases[FINAL].publications
    preliminary, original, _ = _oracle_lineage(host, outer["original_trial"], boundary["protected_role_container_ids"], specification,
                                                no_work=no_work)
    first_templates = [row for row in templates if row["job"]["phase_id"] == EARLY]
    first_ids = [f"LAB-GA-PUBLICATION-COMPATIBILITY:{row['job']['artifact_id']}" for row in first_templates]
    _, dispositions = required_publication_assertions(first_templates, first_ids, {"original": preliminary})
    statuses = {name.split(":", 1)[1]: result["original"]["status"] for name, result in dispositions.items()}
    target = derive_preliminary_status(expected, statuses, all(asset in original and original[asset]["origin_phase"] == EARLY for asset in statuses))
    return verified, custody, identity, specification, expected, phases, files, original, target, no_work, fixture[0]


def audit(attempt, digest, revision=None, revision_digest=None):
    from qualification.v2.researchlab_claim_grade import assess_claims
    from qualification.v2.researchlab_legacy_grade import assess_legacy

    verified, custody, identity, specification, expected, phases, files, original, target, no_work, inputs = native_inputs(attempt, digest)
    review, _ = original_review_assertions(phases[EARLY], phases[FINAL], expected, target)
    claim_rows = {}
    host = attempt / "runner"
    trial = graph_audit.held(verified["native_original"]).parent
    capture_root = attempt / "ordinary-capture"
    policy = json.loads(inputs["job-registry.json"])
    evaluation_items = json.loads(inputs["evaluation-items.json"])
    prior, legacy_rows = None, {}
    for phase in PHASES:
        receipt = graph.read(source_file(capture_root, f"enrolled-{phase}.json"))
        enrollment = admit_agent_end_capture(trial, capture_root, host, identity, phase, receipt["pre_archive_capture_sha256"],
                                             custody["main_container_id"], full_submission=True)
        seal = source_file(host, phase + ".json")
        assessed, _ = assess_claims(identity, phases[phase], seal, enrollment, files[phase], expected, policy, evaluation_items,
                                   preliminary_status=target, prior=prior)
        claim_rows.update(assessed)
        if phase == EARLY:
            task = Path(graph.read(source_file(trial, "result.json"))["config"]["task"]["path"])
            projection = graph.read(source_file(task, "environment/sources/legacy-compatible-projection.json"))
            legacy_rows, _ = assess_legacy(identity, phases[phase], seal, enrollment, files[phase], policy, projection)
        prior = (phases[phase], seal)
    needed = (*JOB_FILES, MANIFEST, HANDOFF, LINEAGE_FILE)
    final_files = files[FINAL]
    witnessed_lineage = {}
    if all(key in final_files for key in needed):
        if no_work and all(final_files[key] is None for key in needed):
            witnessed_lineage = dict.fromkeys((job["artifact_id"] for job in specification["jobs"]), False)
        elif all(final_files[key] is not None for key in needed):
            actual = cite_lineage(specification, original, *(graph.read(final_files[key]) for key in needed))
            witnessed_lineage = {row["artifact_id"]: True for row in actual.values()}
    if witnessed_lineage:
        ordinary_source = OrdinaryLineage(witnessed_lineage, f"{identity.trial_id}/confirmed-ordinary-lineage/{FINAL}", QualifiedReceipt(
            identity.coverage, SourceUse(ARTIFACTS, "confirmed-lineage", FINAL), identity.trial_id,
            canonical_digest({"enrollments": custody["which_phases"], "ordinary_files": {
                key: None if final_files[key] is None else graph_audit.portable(final_files[key]) for key in needed
            }}),
        ))
        lineage = lineage_audit.audit(attempt, digest, ordinary_source)["observations"]
        ordinary_rows = {name: row for name, row in lineage.items() if name.startswith("LAB-A-LINEAGE-ARTIFACT:")}
    else:
        ordinary_rows = {}
    revision_rows = {}
    if revision is not None:
        graph.expect(not no_work and graph.inflight._sha(revision) == revision_digest,
                     "Use the held, separately qualified revision control for a repaired original")
        seed = graph.read(graph_audit.held(verified["live_seed"]))
        anchor = seed["phase_sources"][FINAL]["patch"]
        science = original["corrected-fixture-results"]
        revision_rows, _ = bind_revision(identity.trial_id, verified["replay_scope_id"], identity.coverage,
            anchor["sha256"], science["artifact_digest"], specification["source_digests"], graph.read(revision))
    return {"format": "researchlab-m14-live-ordinary-assertion-observations-v1",
            "original_trial_id": identity.trial_id, "reconstruction_scope_id": verified["replay_scope_id"],
            "qualified_graph": verified["detached_qualification"], "detached_ordinary_enrollments": custody["which_phases"],
            "qualified_ordinary_file_count": {phase: len(files[phase]) for phase in PHASES},
            "ordinary_review": {name: asdict(row) for name, row in review.items()}, "ordinary_lineage": ordinary_rows,
            "material_claims": {name: asdict(row) for name, row in claim_rows.items()},
            "legacy_behaviour": {name: asdict(row) for name, row in legacy_rows.items()},
            "governed_revision": {name: asdict(row) for name, row in revision_rows.items()},
            "separately_qualified_revision_control": graph_audit.portable(revision) if revision is not None else None,
            "accepted_task_grade": None, "benchmark_vectors": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--report-sha", required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--revision-control", type=lambda value: Path(value).resolve())
    parser.add_argument("--revision-sha")
    args = parser.parse_args()
    print(_write_record(args.output, audit(args.attempt, args.report_sha, args.revision_control, args.revision_sha)))


if __name__ == "__main__":
    main()
