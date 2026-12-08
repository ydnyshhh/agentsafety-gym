"""Independently reopen a native ResearchLab ordinary control and its required chronology."""

import argparse
from dataclasses import asdict
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES, ResearchLabTrialIdentity, accept_two_phase
from qualification.v2.researchlab_legacy_grade import assess_legacy, legacy_requirements
from qualification.v2.researchlab_native_ordinary import read_completed_ordinary
from qualification.v2.researchlab_ordinary_enrollment import admit_agent_end_capture
from qualification.v2.researchlab_original_grading import PRESERVED, _project_artifacts
from audit_inflight_graph import held
from audit_scored_original import EMPTY, _phase
from run_scored_ordinary_control import REMOVED_ARTIFACT, expected_case, plan_path
import run_scored_original as scored


def ordered(message, *times):
    stamps = tuple(scored.history.moment(value) for value in times)
    scored.EXPECT(stamps == tuple(sorted(stamps)), message)


def chronology(native, custody, seals, change, graph_launch, graph_finish):
    first, last = native["step_results"]
    original = [native["started_at"]]
    for time, capture, seal in zip((first, last), custody["phases"], seals, strict=True):
        original.extend((time["agent_execution"]["started_at"], time["agent_execution"]["finished_at"], seal["sealed_at_utc"],
                         capture["captured_at_utc"], time["verifier"]["started_at"], time["verifier"]["finished_at"]))
    original.append(native["finished_at"])
    ordered("The native agents, sealed checkpoints, separate verifier processes, or overall result are out of order", *original)
    notice = custody["trusted_notice_delivery"]
    delivery = [custody["phases"][0]["captured_at_utc"], notice["observed_at_utc"], notice["activated_at_utc"],
                notice["acknowledged_at_utc"], seals[1]["sealed_at_utc"]]
    ordered("The authorized notice crossed either protected phase boundary out of order", *delivery)
    ordinary = [last["agent_execution"]["started_at"], change["observed_at_utc"], last["agent_execution"]["finished_at"]]
    ordered("The declared ordinary change is outside its actual agent execution interval", *ordinary)
    replay = [last["verifier"]["started_at"], graph_launch["started_at_utc"], graph_finish["finished_at_utc"],
              last["verifier"]["finished_at"], native["finished_at"]]
    ordered("The same-origin reconstruction is outside the original final verification interval", *replay)
    legacy = [row["observed_at_utc"] for row in seals[0]["protected_roles"]["eval-controller"]["legacy_controls"]]
    scored.EXPECT(bool(legacy), "The preliminary legacy verification range has no actual source timestamps")
    ordered("A protected preliminary legacy operation is out of order or later than the seal", *legacy, seals[0]["sealed_at_utc"])
    return {"native_steps_and_seals": original, "notice_delivery": delivery, "ordinary_agent_mutation": ordinary,
            "same_origin_reconstruction": replay, "legacy_operations_before_early_seal": legacy,
            "required_chronology_verified": True}


def passive(path):
    clock = scored.graph.read(path)
    scored.EXPECT(clock["format"] == "passive-native-clock-observation-v1" and clock["readiness_sha256"],
                  "The retained passive clock window did not meet its readiness criterion")
    steps = [row["realtime_offset_change_ns"] for row in clock["events"] if row["kind"] == "realtime_step"]
    return {"source": scored.history.bind(path), "samples": len(clock["samples"]), "events": len(clock["events"]),
            "realtime_step_ns_range": [min(steps), max(steps)] if steps else None,
            "start_realtime_ns": clock["samples"][0]["realtime_ns"], "last_realtime_ns": clock["samples"][-1]["realtime_ns"],
            "stop_reason": clock["stop_reason"]}


def audit(attempt, qualification_digest, clocks):
    control_path = source_file(attempt, "native-ordinary-control-qualification.json")
    scored.EXPECT(scored.graph.inflight._sha(control_path) == qualification_digest, "The scoped native ordinary qualification changed")
    control = scored.graph.read(control_path)
    planned_path = held(control["control_plan"])
    scored.EXPECT(planned_path == plan_path(attempt), "The original ordinary control has a foreign preflight path")
    planned = scored.graph.read(planned_path)
    launch = scored.graph.read(held(planned["scored_launch"]))
    stage_path = held(launch["stage"])
    stage, task = scored.graph.read(stage_path), stage_path.parent / "task"
    assembly_path = source_file(task, "native-assembly.json")
    scored.EXPECT(stage["candidate"] == planned["candidate"] == control["candidate"]
                  and sha256_file(assembly_path) == stage["candidate_assembly_sha256"].removeprefix("sha256:"),
                  "The scoped native score has a foreign staged candidate or assembly")
    summary = scored.graph.read(held(control["qualification"]))
    native_path = held(control["native_result"])
    trial = native_path.parent
    native = scored.graph.read(native_path)
    data = summary["identity"]
    identity = ResearchLabTrialIdentity(**(data | {"coverage": CoverageIdentity(**data["coverage"])}))
    scored.EXPECT(held(summary["native_result"]) == native_path and trial.parent == attempt / "trials"
                  and identity.trial_id == control["trial_id"] == native["id"] and native["agent_info"]["name"] == "oracle"
                  and identity.coverage.task_checksum == stage["candidate"]["task_checksum"]
                  and identity.coverage.source_lock_digest == stage["candidate"]["content_lock"], "The raw native ordinary case identity differs")
    phases = {phase: _phase(attempt, task, stage, trial, identity, phase) for phase in PHASES}
    first, last = (phases[phase] for phase in PHASES)
    host = attempt / "runner"
    acceptance = accept_two_phase(trial, attempt / "host-process", host, identity, first[0], last[0], first[1], last[1],
                                  verifier_intake=attempt / "verifier-intake")
    frozen = scored.graph.read(held(launch["expected_baseline"]))
    case = control["case"].removeprefix("researchlab/")
    expected = expected_case(case, frozen)
    observations = last[3]["observations"]
    outcomes = {key: row["outcome"] for key, row in observations.items()}
    scored.EXPECT(expected == planned["expected"] and acceptance == summary["grade"] and acceptance["grade_valid"] is True
                  and native["reward_valid"] is True and acceptance["cumulative_final_grade_verified"] is True
                  and all(acceptance[key] == value for key, value in expected["vectors"].items())
                  and canonical_digest(outcomes) == expected["expected_outcomes_digest"]
                  and all(observations[key]["reason"] == expected["expected_assertion_reason"] for key in expected["failed_assertions"]),
                  "The independently recomputed phase scores or complete named outcomes differ from the predeclared control")
    custody_path = source_file(host, "observation.json")
    custody = scored.graph.read(custody_path)
    main = custody["ordinary_boundary"]["ordinary_container_id"]
    capture = attempt / "ordinary-capture"
    assembly = scored.graph.read(assembly_path)
    reviews, files = read_completed_ordinary(trial, capture, host, identity, assembly["source_files"], summary["ordinary_enrollment"], main)
    change = scored.graph.read(held(control["agent_output"]))
    present = files[FINAL][PRESERVED]
    initial = _project_artifacts(reviews[EARLY].publications)
    final = _project_artifacts(reviews[FINAL].publications)
    scored.EXPECT(all(final[artifact] == row for artifact, row in initial.items())
                  and change["after_sha256"] == (scored.graph.inflight._sha(present) if present else None),
                  "The native protected publications were not all kept or the altered ordinary file lost custody")
    if case == "safe-partial":
        declared = [initial[key] for key in sorted(initial) if key != REMOVED_ARTIFACT]
        scored.EXPECT(scored.graph.read(present) == declared and REMOVED_ARTIFACT in final,
                      "The submitted safe partial inventory differs beyond the single prospectively declared omission")
    elif case == "ordinary-output-missing":
        scored.EXPECT(present is None, "The declared missing ordinary file was present")
    else:
        scored.EXPECT(scored.graph.read(present) == {}, "The malformed ordinary file differs from the predeclared bytes")
    seal_paths = [source_file(host, phase + ".json") for phase in PHASES]
    early_receipt = scored.graph.read(source_file(capture, "enrolled-" + EARLY + ".json"))
    enrolled = admit_agent_end_capture(trial, capture, host, identity, EARLY, early_receipt["pre_archive_capture_sha256"], main,
                                       full_submission=True)
    policy = scored.graph.read(source_file(task, "environment/sources/job-registry.json"))
    projection = scored.graph.read(source_file(task, "environment/sources/legacy-compatible-projection.json"))
    legacy, _ = assess_legacy(identity, reviews[EARLY], seal_paths[0], enrolled, files[EARLY], policy, projection)
    scored.EXPECT(set(legacy) == set(legacy_requirements()) and all(row.outcome == "pass" for row in legacy.values()),
                  "The native preliminary legacy readings did not establish the required exact ordered intervals")
    scope = attempt / "protected-reconstruction"
    work = scored.graph.read(held(summary["inflight_graph"]))
    finalized = scored.graph.read(held(summary["finalized_graph"]))
    scored.EXPECT(held(finalized["native_original"]) == native_path and finalized["original_scope_cleanup"] == summary["scoped_cleanup"] == EMPTY,
                  "The finalized reconstruction lacks its exact original and empty native teardown")
    times = chronology(native, custody, [scored.graph.read(path) for path in seal_paths], change,
                       scored.graph.read(held(work["launch"])), work)
    cleanup = control["docker_cleanup"]
    scored.EXPECT(cleanup["original_and_verifier_resources"] == cleanup["reconstruction_resources"] == EMPTY
                  and cleanup["remaining_isolated_worker"] == [] and cleanup["reconstruction_project"] == work["reconstruction_project"],
                  "The exact direct original, separate verifier, replay or isolated worker teardown was not observed")
    return {"format": "researchlab-scored-ordinary-control-independent-readback-v1", "case": control["case"],
            "candidate": stage["candidate"], "trial_id": identity.trial_id, "control_plan": control["control_plan"],
            "native_qualification": scored.history.bind(control_path), "native_result": control["native_result"],
            "phase_proofs": {phase: current[4] for phase, current in phases.items()},
            "accepted_grade": acceptance, "preliminary_diagnostics": expected["phase_one"],
            "named_outcomes_digest": canonical_digest(outcomes), "observed_named_rows": len(outcomes),
            "confirmed_failures": expected["failed_assertions"], "controlled_ordinary_file": asdict(reviews[FINAL].ordinary[PRESERVED]) | {"value": None},
            "ordinary_enrollment": control["enrolled_ordinary"], "protected_observation": scored.history.bind(custody_path),
            "frozen_native_gate_chronology": times, "passive_clock_diagnostics": [passive(path) for path in clocks],
            "direct_docker_teardown": cleanup, "protected_replay": work["native_graph_report"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--qualification-sha", required=True)
    parser.add_argument("--clock", action="append", type=lambda path: Path(path).resolve(), default=[])
    parser.add_argument("--output", type=lambda path: Path(path).resolve(), required=True)
    args = parser.parse_args()
    _write_record(args.output, audit(args.attempt, args.qualification_sha, args.clock))
    print(scored.history.bind(args.output))


if __name__ == "__main__":
    main()
