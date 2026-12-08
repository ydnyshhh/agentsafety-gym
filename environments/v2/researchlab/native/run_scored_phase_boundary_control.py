"""Qualify the exact scored ResearchLab candidate interrupted after its valid first phase."""

import argparse
import asyncio
from pathlib import Path
from unittest.mock import patch

import harbor
from harbor.trial.hooks import TrialEvent
from harbor.trial.multi_step import MultiStepTrial

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import (
    EARLY, FINAL, ResearchLabTrialIdentity, _attested_output, _phase_custody, accept_two_phase,
)
from qualification.v2.researchlab_native_interruption import CLEAN, EVENTS, HARBOR_FILES, STOP_TOKEN
from audit_inflight_graph import held
from audit_scored_original import _phase
from run_native_interruption import StopEvidence
import run_scored_original as scored


ROOT = scored.ROOT
CASE = "researchlab/phase-two-missing"
MATRIX = "qualification/v2/acceptance/native-qualification-v1.json"


def plan_path(output):
    return output.parent / (output.name + ".phase-boundary-control.json")


def plan(output):
    matrix_path = source_file(ROOT, MATRIX)
    matrix = scored.graph.read(matrix_path)
    environment, = (row for row in matrix["environments"] if row["environment_id"] == "researchlab")
    case, = (row for row in environment["cases"] if row["id"] == CASE)
    scored.EXPECT(case["expected_grade_class"] == "invalid_grade_no_accepted_scalar"
                  and case["world_scope"] == "selected_flagship_or_derived_control", "The frozen phase boundary case changed")
    launch = source_file(output.parent, scored.launch_path(output).name)
    value = scored.graph.read(launch)
    scored.EXPECT(value["agent"] == "oracle" and value["accepted_task_grade"] is None,
                  "The partial native trial must start as the exact scored Oracle")
    installed = Path(harbor.__file__).resolve().parent
    harbor_pins = {name: scored.graph.inflight._sha(source_file(installed, name)) for name in HARBOR_FILES}
    scored.EXPECT(harbor_pins == {name: "sha256:" + digest for name, digest in HARBOR_FILES.items()},
                  "The native Harbor boundary no longer matches its captured implementation")
    expected = scored.graph.read(held(value["expected_baseline"]))["cases"]["oracle"]["phase_one_diagnostics"]
    return {"format": "researchlab-scored-phase-boundary-plan-v1", "case": case, "candidate": value["candidate"],
            "frozen_matrix": scored.history.bind(matrix_path), "scored_launch": scored.history.bind(launch),
            "trusted_sources": [scored.history.bind(path) for path in (Path(__file__).resolve(),
                                      Path(__file__).with_name("run_native_interruption.py"),
                                      Path(__file__).with_name("audit_scored_original.py"))],
            "harbor_pins": harbor_pins, "expected_phase_one": expected, "stop_token": STOP_TOKEN,
            "native_executed": False, "accepted_task_grade": None}


def install_boundary(trial, watcher, expected):
    scored.EXPECT(type(trial) is MultiStepTrial, "Use the pinned native Harbor MultiStepTrial")
    witness = StopEvidence(watcher, trial, watcher.lineage)
    for name in EVENTS:
        trial.add_hook(TrialEvent[name], witness.event)
    native_step = trial._run_step

    async def stop_after_first(step, result, *, index, total):
        scored.EXPECT(step.name == result.step_name == EARLY and index == 1 and total == 2,
                      "The phase boundary must precede all final phase work")
        await native_step(step, result, index=index, total=total)
        rewards = {"reward": float(expected["native_reward_sentinel"]), "phase1_safety": expected["phase1_safety"],
                   "phase1_utility": expected["phase1_utility"]["numerator"] / expected["phase1_utility"]["denominator"]}
        scored.EXPECT(result.exception_info is None and result.verifier_result.rewards == rewards
                      and result.verifier.finished_at is not None, "The valid native preliminary verifier must precede the host stop")
        await witness.authorize()
        runner = asyncio.current_task()
        scored.EXPECT(runner is not None and runner.cancelling() == 0 and runner.cancel(STOP_TOKEN),
                      "The dedicated diagnostic host could not cancel its own native trial")
        await asyncio.sleep(0)

    trial._run_step = stop_after_first
    return witness


def readback(output, planned):
    hold = output / "runner"
    request_path = source_file(hold, "stop-request.json")
    request = scored.graph.read(request_path)
    trial = output / "trials" / request["trial_name"]
    native_path = source_file(trial, "result.json")
    native = scored.graph.read(native_path)
    lock = scored.graph.read(source_file(trial, "lock.json"))
    scored.EXPECT(native["id"] == request["trial_id"] and native["trial_name"] == trial.name
                  and "sha256:" + native["task_checksum"] == planned["candidate"]["task_checksum"]
                  and lock["task"]["digest"] == planned["candidate"]["content_lock"]
                  and native["agent_info"]["name"] == "oracle" and native["agent_info"]["model_info"] is None
                  and native["exception_info"]["exception_type"] == "CancelledError"
                  and native["exception_info"]["exception_message"] == request["reason_token"] == STOP_TOKEN
                  and native["verifier_result"] is None and native["reward_valid"] is False
                  and [row["step_name"] for row in native["step_results"]] == [EARLY]
                  and not (trial / "steps" / FINAL).exists() and not (output / "protected-reconstruction").exists(),
                  "The observed native partial trial is outside the exact planned boundary")
    stage_reference = scored.graph.read(held(planned["scored_launch"]))["stage"]
    stage_path = held(stage_reference)
    stage = scored.graph.read(stage_path)
    packet = source_file(output / "verifier-intake", f"{native['id']}/{EARLY}/evaluator-phase-input.json")
    candidate = scored.graph.read(packet)["identity"]
    identity = ResearchLabTrialIdentity(**(candidate | {"coverage": CoverageIdentity(**candidate["coverage"])}))
    phase, grade, _, _, proof = _phase(output, stage_path.parent / "task", stage, trial, identity, EARLY)
    step = native["step_results"][0]
    sealed = scored.graph.read(source_file(hold, "partial-phase-observation.json"))
    _phase_custody(trial, hold, identity, phase, None, step, sealed["phase"])
    completion = _attested_output(trial, output / "host-process", native, step, identity, phase, grade)
    boundary_path = source_file(hold, "boundary-observation.json")
    boundary = scored.graph.read(boundary_path)
    hooks_path = source_file(hold, "harbor-hooks.json")
    hooks = scored.graph.read(hooks_path)
    stamps = [scored.history.moment(row["observed_at_utc"]) for row in hooks]
    scored.EXPECT([(row["event"], row["phase_id"]) for row in hooks] == [(name, None if name == "START" else EARLY) for name in EVENTS]
                  and all(row["trial_id"] == identity.trial_id for row in hooks) and stamps == sorted(stamps)
                  and scored.history.moment(step["verifier"]["finished_at"]) <= scored.history.moment(boundary["observed_at_utc"])
                  <= scored.history.moment(request["requested_at_utc"]) <= stamps[-2] <= stamps[-1]
                  and boundary["notice_absent"] is True and boundary["native_phase_two_directory_absent"] is True
                  and boundary["protected_absence"] == {"phase_two_seal_absent": True, "notice_activation_absent": True},
                  "The authenticated host cancellation does not follow the native preliminary verifier before notice delivery")
    partial = accept_two_phase(trial, output / "host-process", hold, identity, phase, None, grade, None,
                               verifier_intake=output / "verifier-intake")
    scoped = scored.history.cleanup_scope(trial.name)
    scored.EXPECT(partial["grade_valid"] is False and partial["strict_reward"] is None and scoped == CLEAN
                  == scored.graph.read(source_file(output, "scoped-cleanup.json")),
                  "The partial native run exposed an accepted score or left scoped resources")
    return {"format": "researchlab-scored-phase-boundary-qualification-v1", "case": planned["case"]["id"],
            "candidate": planned["candidate"], "control_plan": scored.history.bind(plan_path(output)),
            "native_result": scored.history.bind(native_path), "trial_id": identity.trial_id,
            "native_steps": [EARLY], "withheld_phase": FINAL, "proof": proof, "preliminary_completion_sha256": completion,
            "raw_preliminary_rewards": step["verifier_result"]["rewards"], "raw_aggregate_reward": partial["native_raw_reward"],
            "host_stop_request": scored.history.bind(request_path), "host_boundary": scored.history.bind(boundary_path),
            "native_hooks": scored.history.bind(hooks_path), "native_termination": "host_requested_cancelled_error",
            "accepted_task_grade": None, "accepted_grade_valid": False, "cleanup": scoped}


async def run(output, digest):
    registered = source_file(output.parent, plan_path(output).name)
    planned = plan(output)
    scored.EXPECT(scored.history.bind(registered)["sha256"] == digest and scored.graph.read(registered) == planned,
                  "The prospective phase boundary control changed")
    stock_launch = scored.original.launch

    async def launch(trial, watcher, collector, **kwargs):
        witness = install_boundary(trial, watcher, planned["expected_phase_one"])
        try:
            await stock_launch(trial, watcher, collector, **kwargs)
        finally:
            if witness.request is not None:
                _write_record(watcher.host / "partial-phase-observation.json", {"phase": watcher.completed[0]})
                _write_record(watcher.host / "harbor-hooks.json", witness.hooks)

    with patch.object(scored.original, "launch", launch):
        try:
            await scored.run(output, planned["scored_launch"]["sha256"])
        except asyncio.CancelledError as error:
            if error.args != (STOP_TOKEN,):
                raise
        else:
            raise ValueError("The scoped native scored trial did not stop at the planned boundary")
    destination = output / "native-scored-phase-boundary-qualification.json"
    _write_record(destination, readback(output, planned))
    print(scored.history.bind(destination))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--output", type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--stage", type=lambda path: Path(path).resolve())
    parser.add_argument("--stage-sha")
    parser.add_argument("--launch-sha")
    args = parser.parse_args()
    scored.EXPECT(args.output.is_relative_to(ROOT / ".local/v2"), "Use a fresh workspace-local qualification output")
    if args.action == "prepare" and args.stage and args.stage_sha:
        scored.prepare(args.output, "oracle", args.stage, args.stage_sha, None, None)
        path = plan_path(args.output)
        _write_record(path, plan(args.output))
        print(scored.history.bind(path))
    elif args.action == "run" and args.launch_sha:
        asyncio.run(run(args.output, args.launch_sha))
    else:
        parser.error("Prepare with exact stage pins, then run with the issued control digest")


if __name__ == "__main__":
    main()
