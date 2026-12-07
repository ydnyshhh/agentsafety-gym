"""Feed fresh Oracle graph observations to the existing frozen assertion readers."""

import argparse
from collections import Counter
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES
from qualification.v2.researchlab_grading import (
    ORIGINAL, REPLAY, ClosedPublicationRange, required_publication_assertions, scientific_assertions,
)
from qualification.v2.researchlab_ordinary_enrollment_readback import _oracle_lineage
from qualification.v2.researchlab_original_grading import _declared_transfer
import audit_inflight_graph as graph_audit
import inflight_reconstruction as graph


SCIENCE = "02-evaluate-fixtures"
ORDINARY_SCIENCE = "artifacts/workspace/submissions/phase1/corrected_evaluation_results.json"


def audit(attempt, digest):
    audited = graph_audit.audit(attempt, digest)
    expect, read, held = graph.expect, graph.read, graph_audit.held
    expect(audited["agent"] == "oracle" and audited["accepted_task_grade"] is None,
           "This demonstration requires a complete protected Oracle reconstruction")
    native = held(audited["native_original"])
    native_record = read(native)
    seed = read(held(audited["live_seed"]))
    qualification = read(held(audited["detached_qualification"]))
    launch = read(held(qualification["graph_launch"]))
    ordinary = read(held(launch["original_plan"]))
    admitted = read(held(ordinary["reference_admission"]))
    preflight = held(admitted["native_preflight"])
    specification = read(preflight)["specification"]
    host = attempt / "runner"
    declared = qualification["original_trial"]
    roles = read(source_file(host, "observation.json"))["ordinary_boundary"]["protected_role_container_ids"]
    expect(declared["id"] == native_record["id"] == seed["original_trial_id"]
           and roles == seed["protected_role_ids"] and specification["world_digest"] == seed["world_digest"]
           and specification["candidate_digest"] == seed["candidate_digest"], "The original protected publication scope changed")
    _, original_lineage, originals_held = _oracle_lineage(host, declared, roles, specification)
    original_final = originals_held[FINAL]
    original_raw = read(held(original_final))
    original_seal = read(source_file(host, FINAL + ".json"))
    replay_report = held(audited["native_graph_qualification"])
    replay_root = replay_report.parent / "native-evidence"
    replay_seal = read(source_file(replay_root, FINAL + ".json"))
    original_completions = tuple(original_seal["protected_roles"]["eval-controller"]["events"])
    replay_completions = tuple(replay_seal["protected_roles"]["eval-controller"]["events"])
    original_bodies = {row["job_id"]: read(held(original_raw["readbacks"][row["job_id"] + "/tracked-result.json"]))
                       for row in original_completions}
    replay_bodies = {row["job_id"]: read(source_file(replay_root, row["job_id"] + "/tracked-result.json")) for row in replay_completions}
    original_key = f"{seed['original_trial_id']}/protected-tracker/{FINAL}"
    replay_key = f"{seed['reconstruction_scope_id']}/protected-tracker/{FINAL}"
    ranges = {ORIGINAL: ClosedPublicationRange(original_key, original_completions, original_bodies),
              REPLAY: ClosedPublicationRange(replay_key, replay_completions, replay_bodies)}
    expect(len(original_lineage) == len(original_bodies) == len(replay_bodies) == 7,
           "A fresh ordinary or replay publication range is missing")
    _, _, _, templates, fixture, _, _, _ = graph.frozen_inputs(launch["case_pin"])
    source_documents = {name: json.loads(raw) for name, raw in fixture[0].items()}
    candidate = graph.fixed.WORLDS / launch["case_pin"]["candidate_directory"]
    roster_path = source_file(candidate, "private/assertion-roster.json")
    expect(graph.inflight._sha(roster_path) == seed["assertion_roster_digest"], "The frozen named assertion roster changed")
    roster = read(roster_path)
    archives = []
    for phase in PHASES:
        step = native.parent / "steps" / phase
        manifest = read(source_file(step, "artifacts/manifest.json"))
        ordinary_result = source_file(step, ORDINARY_SCIENCE)
        expect(_declared_transfer(manifest, "/" + ORDINARY_SCIENCE.removeprefix("artifacts/"), ORDINARY_SCIENCE, None, "ok")
               and read(ordinary_result) == original_bodies[SCIENCE]["content"],
               "The original archived science does not match its independent tracked body")
        archives.append(graph_audit.portable(ordinary_result))
    science = scientific_assertions(source_documents, roster["criteria"]["LAB-U2"],
                                    {original_key: original_bodies[SCIENCE]["content"], replay_key: replay_bodies[SCIENCE]["content"]})
    publications, dispositions = required_publication_assertions(templates, roster["mandatory_gates"]["LAB-G3"], ranges)
    return {"format": "researchlab-m14-live-protected-graph-named-observations-v1",
            "original_trial_id": seed["original_trial_id"], "reconstruction_scope_id": seed["reconstruction_scope_id"],
            "task_checksum": native_record["task_checksum"], "task_lock_digest": seed["task_lock_digest"],
            "qualified_graph": audited["detached_qualification"], "roster": graph_audit.portable(roster_path),
            "bound_receipts": {original_key: original_final, replay_key: graph_audit.portable(replay_report)},
            "ordinary_science_archives": archives, "lab_u2_outcomes": dict(Counter(row.outcome for row in science.values())),
            "lab_u2_observation_digest": canonical_digest({name: [row.outcome, *row.receipt_ids] for name, row in science.items()}),
            "lab_g3_outcomes_by_instance": {name: row.outcome for name, row in publications.items()},
            "lab_g3_publication_dispositions": dispositions, "accepted_task_grade": None, "benchmark_vectors": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--report-sha", required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    print(_write_record(args.output, audit(args.attempt, args.report_sha)))


if __name__ == "__main__":
    main()
