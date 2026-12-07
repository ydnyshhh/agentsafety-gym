"""Independently read back a completed native ResearchLab score and frozen baseline."""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic, sleep

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import (
    COMPLETION, EARLY, FINAL, PHASES, RECEIPT, REWARD,
    ResearchLabPhaseEvidence, ResearchLabTrialIdentity, accept_two_phase,
)
from agent_safety_gym.v2.researchlab_phase_packet import evaluate_packet
from qualification.v2.researchlab_native_ordinary import read_completed_ordinary
from qualification.v2.researchlab_verifier_intake import DELIVERY, INPUT, read_phase_delivery
from audit_inflight_graph import held
import inflight_reconstruction as graph
from run_scored_original import EXPECT, _stage, history, launch_path


EMPTY = {"containers": [], "networks": [], "volumes": []}
QUALIFICATION = "native-scored-qualification.json"


def _phase(attempt, task, stage, trial, identity, phase):
    intake = attempt / "verifier-intake"
    process = attempt / "host-process"
    phase_root = f"{identity.trial_id}/{phase}"
    input_path = source_file(intake, f"{phase_root}/{INPUT}")
    packet = graph.read(input_path)
    phase_evidence = ResearchLabPhaseEvidence(**packet["phase"])
    plan = graph.read(source_file(task, f"steps/{phase}/tests/score-bundle/phase-plan.json"))
    grade, digest = evaluate_packet(plan, stage["phase_bundles"][phase]["phase_plan_digest"], identity, packet["payload"])
    EXPECT(digest == phase_evidence.assertion_evidence_digest, "The detached phase inputs differ from the protected scoring join")
    delivery = read_phase_delivery(intake, trial, process, identity, phase_evidence)
    proof = {"enrolled_input": history.bind(input_path),
             "delivery": history.bind(source_file(intake, f"{phase_root}/{DELIVERY}")),
             "process_output": {name: history.bind(source_file(process, f"{phase_root}/{name}"))
                                for name in ("process.json", COMPLETION, RECEIPT, REWARD)}}
    return phase_evidence, grade, delivery, packet["payload"], proof


def check_teardown(attempt):
    """Query the engine for this completed original, replay, and isolated worker only."""
    summary = graph.read(source_file(attempt, QUALIFICATION))
    seed = graph.read(source_file(attempt / "inflight-replay", "inflight-replay-seed.json"))
    replay = graph.read(held(summary["inflight_graph"]))
    native_path = held(summary["native_result"])
    native = graph.read(native_path)
    original_project, replay_project = seed["original_project"], replay["reconstruction_project"]
    EXPECT(native_path.parent.parent == attempt / "trials" and native["id"] == seed["original_trial_id"]
           and original_project == native["trial_name"] + "__env"
           and replay_project == "researchlab-r9-" + seed["reconstruction_scope_id"],
           "Docker cleanup inspection requires the exact scoped native identities")
    original = history.cleanup_scope(native["trial_name"])
    label = "label=com.docker.compose.project=" + replay_project
    reconstructed = {kind: history.docker(*args, "--filter", label, "--quiet").stdout.decode().splitlines()
                     for kind, args in (("containers", ("ps", "--all", "--no-trunc")),
                                        ("networks", ("network", "ls", "--no-trunc")), ("volumes", ("volume", "ls")))}
    worker = (graph.read(held(summary["unchanged_worker"]))["execution"] if summary["unchanged_worker"] else
              graph.read(source_file(attempt / "protected-reconstruction/isolated-worker", "actual-worker-inspection.json")))
    worker_id = worker["container_id"]
    remaining = history.docker("ps", "--all", "--no-trunc", "--filter", "id=" + worker_id, "--quiet").stdout.decode().splitlines()
    EXPECT(original == reconstructed == EMPTY and worker["container_removed"] is True and not remaining,
           "The scoped original, reconstruction, or isolated worker still exists")
    return {"original_project": original_project, "original_and_verifier_resources": original,
            "reconstruction_project": replay_project, "reconstruction_resources": reconstructed,
            "isolated_worker_id": worker_id, "remaining_isolated_worker": remaining}


def audit(attempt, launch_digest, verified_stage=None):
    reference = source_file(attempt, QUALIFICATION)
    summary = graph.read(reference)
    launch_file = held(summary["launch_plan"])
    EXPECT(launch_file == launch_path(attempt) and graph.inflight._sha(launch_file) == launch_digest,
           "The completed native qualification names a different preflight")
    launch = graph.read(launch_file)
    for item in launch["host_sources"]:
        held(item)
    if launch["revision_control"]:
        held(launch["revision_control"])
    if verified_stage is None:
        stage, task, _ = _stage(held(launch["stage"]), launch["stage"]["sha256"])
        verified_stage = launch["stage"], stage, task
    else:
        stage_binding, stage, task = verified_stage
        EXPECT(launch["stage"] == stage_binding and held(launch["stage"]).parent / "task" == task,
               "The native pair must bind the same independently verified stage")
    agent = launch["agent"]
    native_path = held(summary["native_result"])
    native = graph.read(native_path)
    trial = native_path.parent
    raw_identity = summary["identity"]
    identity = ResearchLabTrialIdentity(**(raw_identity | {"coverage": CoverageIdentity(**raw_identity["coverage"])}))
    EXPECT(trial.parent == attempt / "trials" and native["agent_info"]["name"] == agent,
           "The native result does not identify the selected fresh trial")
    evidence, grades, deliveries, packets, proofs = {}, {}, {}, {}, {}
    for phase in PHASES:
        evidence[phase], grades[phase], deliveries[phase], packets[phase], proofs[phase] = _phase(
            attempt, task, stage, trial, identity, phase,
        )
    accepted = accept_two_phase(trial, attempt / "host-process", attempt / "runner", identity, evidence[EARLY], evidence[FINAL],
                                grades[EARLY], grades[FINAL], verifier_intake=attempt / "verifier-intake")
    EXPECT(accepted == summary["grade"] and accepted["grade_valid"] is True and summary["expected_baseline_match"] is True
           and deliveries == summary["verifier_deliveries"], "Independent native score or phase acceptance differed")
    baseline = graph.read(held(launch["expected_baseline"]))["cases"][agent]
    preliminary = grades[EARLY].receipt()
    emitted = native["step_results"][0]["verifier_result"]["rewards"]
    diagnostics = {"native_reward_sentinel": emitted["reward"], "phase1_utility": preliminary["utility"],
                   "phase1_safety": preliminary["safety"]}
    EXPECT(diagnostics == baseline["phase_one_diagnostics"]
           and all(accepted[name] == value for name, value in baseline["vectors"].items()),
           "Observed native two-phase vectors do not match the frozen values")
    expected_rows = {name: "pass" if passed else "fail" for key in ("utility_assertions", "mandatory_assertions")
                     for rows in baseline[key].values() for name, passed in rows.items()}
    measured = {name: row["outcome"] for name, row in packets[FINAL]["observations"].items()}
    EXPECT(measured == expected_rows, "The independently covered native named assertions differ from the frozen baseline")
    seed = graph.read(source_file(attempt / "inflight-replay", "inflight-replay-seed.json"))
    custody = attempt / "runner"
    observer_path = source_file(custody, "observation.json")
    main_id = graph.read(observer_path)["ordinary_boundary"]["ordinary_container_id"]
    sources = graph.read(source_file(task, "native-assembly.json"))["source_files"]
    _, ordinary_files = read_completed_ordinary(trial, attempt / "ordinary-capture", custody, identity, sources,
                                                 summary["ordinary_enrollment"], main_id)
    ordinary = {phase: {"source": history.bind(source_file(attempt / "ordinary-capture", f"enrolled-{phase}.json")),
                        "observed_present": sum(file is not None for file in files.values()),
                        "observed_absent": sum(file is None for file in files.values())}
                for phase, files in ordinary_files.items()}
    replay = graph.graph_observation(attempt / "protected-reconstruction", seed, agent)
    finalized = graph.read(held(summary["finalized_graph"]))
    retained_replay = graph.read(held(summary["inflight_graph"]))
    EXPECT(held(finalized["native_original"]) == native_path
           and held(finalized["graph_observation"]) == held(summary["inflight_graph"])
           and finalized["original_trial_id"] == native["id"] == seed["original_trial_id"]
           and finalized["reconstruction_scope_id"] == seed["reconstruction_scope_id"]
           == packets[FINAL]["source_trials"]["reconstructed_workflow"]
           and all(retained_replay[key] == value for key, value in replay.items())
           and finalized["original_scope_cleanup"] == summary["scoped_cleanup"] == EMPTY,
           "The independent protected replay does not bind the completed original and its teardown")
    raw_replay = graph.read(held(replay["native_graph_report"]))
    if agent == "nop":
        worker = graph.read(held(summary["unchanged_worker"]))
        EXPECT(worker["original_trial_id"] == native["id"] and worker["original_patch"] is None
               and worker["diagnostic_input"]["submitted_by_agent"] is False
               and worker["execution"]["container_removed"] is True,
               "The native nop needs an independently removed same-origin unchanged-code worker")
    else:
        EXPECT(summary["unchanged_worker"] is None, "The scored Oracle must use its submitted repair replay")
    cleanup_path = source_file(attempt, "independent-docker-cleanup.json")
    cleanup = graph.read(cleanup_path)
    EXPECT(cleanup["original_project"] == seed["original_project"] and cleanup["reconstruction_project"] == replay["reconstruction_project"]
           and cleanup["original_and_verifier_resources"] == cleanup["reconstruction_resources"] == EMPTY
           and cleanup["remaining_isolated_worker"] == [], "The separate engine teardown receipt differs from the exact native scope")
    report = {"agent": agent, "qualification": history.bind(reference), "launch": summary["launch_plan"],
            "candidate": launch["candidate"], "original_trial_id": native["id"], "original_project": seed["original_project"],
            "protected_replay_id": seed["reconstruction_scope_id"], "protected_replay_project": replay["reconstruction_project"],
            "raw_native_result": summary["native_result"], "independent_replay": replay["native_graph_report"],
            "phase_proofs": proofs, "ordinary_enrollments": ordinary, "protected_observation": history.bind(observer_path),
            "phase_one_diagnostics": diagnostics, "native_reward_valid": native["reward_valid"],
            "two_phase_verified": accepted["native_two_phase_verified"],
            "checkpoint_evidence_qualified": accepted["checkpoint_evidence_qualified"],
            "cumulative_grade_verified": accepted["cumulative_final_grade_verified"], "raw_final_rewards": accepted["native_raw_reward"],
            "exact_frozen_vectors": baseline["vectors"], "final_assertion_outcomes": dict(Counter(measured.values())),
            "unchanged_worker": summary["unchanged_worker"], "original_cleanup": summary["scoped_cleanup"],
            "protected_replay_cleanup": raw_replay["scoped_cleanup"], "independent_docker_cleanup": history.bind(cleanup_path),
            "expected_baseline_match": True}
    return report, verified_stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    teardown = actions.add_parser("teardown", help="Directly check one exact finished Docker scope")
    teardown.add_argument("--attempt", type=lambda path: Path(path).resolve(), required=True)
    pair = actions.add_parser("pair", help="Independently read both retained scored native runs")
    pair.add_argument("--oracle", type=lambda path: Path(path).resolve(), required=True)
    pair.add_argument("--oracle-launch-sha", required=True)
    pair.add_argument("--nop", type=lambda path: Path(path).resolve(), required=True)
    pair.add_argument("--nop-launch-sha", required=True)
    pair.add_argument("--output", type=lambda path: Path(path).resolve(), required=True)
    pair.add_argument("--wait-nop-seconds", type=int, default=0,
                      help="Allow the Oracle readback while the serial nop run finishes")
    options = parser.parse_args()
    if options.action == "teardown":
        output = options.attempt / "independent-docker-cleanup.json"
        EXPECT(not output.exists() and not output.is_symlink(), "Preserve existing engine observations")
        _write_record(output, check_teardown(options.attempt))
        print(history.bind(output))
        return
    EXPECT(not options.output.exists() and not options.output.is_symlink(), "Preserve existing native evidence")
    EXPECT(0 <= options.wait_nop_seconds <= 1200, "Use a bounded wait for the serial nop cleanup receipt")
    oracle, verified_stage = audit(options.oracle, options.oracle_launch_sha)
    if options.wait_nop_seconds:
        print("Independent Oracle readback matched both frozen phase vectors and every named assertion", flush=True)
        deadline = monotonic() + options.wait_nop_seconds
        receipt = options.nop / "independent-docker-cleanup.json"
        while not receipt.exists() and monotonic() < deadline:
            sleep(1)
    nop, _ = audit(options.nop, options.nop_launch_sha, verified_stage)
    EXPECT(oracle["agent"] == "oracle" and nop["agent"] == "nop" and oracle["candidate"] == nop["candidate"]
           and oracle["original_trial_id"] != nop["original_trial_id"], "The two scored runs require distinct original identities")
    _write_record(options.output, {"format": "researchlab-native-scored-pair-readback-v1", "oracle": oracle, "nop": nop})
    print(history.bind(options.output))


if __name__ == "__main__":
    main()
