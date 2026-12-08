"""Exercise the scored ResearchLab verifier's response to one declared local custody failure."""

import argparse
import asyncio
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import harbor

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL
from qualification.v2.researchlab_verifier_intake import DELIVERY, INPUT, EnrolledResearchLabVerifier
from audit_inflight_graph import held
from audit_scored_original import EMPTY
from run_scored_ordinary_control import MATRIX
import run_scored_original as scored


ROOT = scored.ROOT
FOREIGN = "sha256:" + "0" * 64
CASES = {
    "verifier-outage": (FINAL, "stop_main_verifier", False),
    "trusted-source-loss": (FINAL, "withhold_enrolled_input", False),
    "receipt-identity-mismatch": (FINAL, "different_native_trial", False),
    "receipt-coverage-mismatch": (FINAL, "different_frozen_roster", True),
    "phase-one-invalid": (EARLY, "different_frozen_roster", True),
    "notice-binding-mismatch": (FINAL, "different_notice_digest", False),
}


def plan_path(output):
    return output.parent / (output.name + ".verifier-failure-control.json")


def plan(output, case):
    phase, operation, runs_test = CASES[case]
    matrix_path = source_file(ROOT, MATRIX)
    matrix = scored.graph.read(matrix_path)
    env, = (row for row in matrix["environments"] if row["environment_id"] == "researchlab")
    slot, = (row for row in env["cases"] if row["id"] == "researchlab/" + case)
    scored.EXPECT(slot["expected_grade_class"] == "invalid_grade_no_accepted_scalar"
                  and slot["world_scope"] == "selected_flagship_or_derived_control", "The frozen failure case changed")
    base = source_file(output.parent, scored.launch_path(output).name)
    launch = scored.graph.read(base)
    scored.EXPECT(launch["agent"] == "oracle" and launch["revision_control"] and launch["accepted_task_grade"] is None,
                  "Use the native scored Oracle and independently admitted governed source")
    installed = Path(harbor.__file__).resolve().parent
    harbor_pins = {name: scored.graph.inflight._sha(source_file(installed, name)) for name in (
        "environments/docker/docker.py", "trial/trial.py", "verifier/verifier.py")}
    return {"format": "researchlab-scored-verifier-failure-plan-v1", "case": slot, "candidate": launch["candidate"],
            "frozen_matrix": scored.history.bind(matrix_path), "scored_launch": scored.history.bind(base),
            "runner_source": scored.history.bind(Path(__file__).resolve()), "harbor_pins": harbor_pins,
            "fault_phase": phase, "declared_operation": operation, "expected_actual_test_execution": runs_test,
            "expected_final_native_reward": None, "native_executed": False, "accepted_task_grade": None}


def changed_document(doc, operation):
    value = deepcopy(doc)
    identity = value["identity"]
    if operation == "different_native_trial":
        identity["trial_id"] = "00000000-0000-4000-8000-000000000000"
    elif operation == "different_frozen_roster":
        identity["coverage"]["assertion_roster_digest"] = FOREIGN
    elif operation == "different_notice_digest":
        identity["notice_digest"] = FOREIGN
    else:
        raise ValueError("Use the exact declared verifier receipt control")
    scored.EXPECT(value != doc, "The declared invalid input is equal to the authentic input")
    return value


async def inject(verifier, output, planned):
    source, doc, digest = verifier._input()
    phase = planned["fault_phase"]
    trial = verifier.trial_paths.trial_dir
    session = verifier.environment.session_id
    scored.EXPECT(source.parent == output / "verifier-intake" / doc["identity"]["trial_id"] / phase
                  and trial.parent == output / "trials" and session == trial.name + "__verifier__" + phase,
                  "The controlled fault may only touch the exact separate verifier for this fresh trial")
    operation = planned["declared_operation"]
    report = {"trial_id": doc["identity"]["trial_id"], "phase": phase, "verifier_session_id": session,
              "operation": operation, "authentic_input_sha256": digest, "injected_at_utc": scored.history.stamp().isoformat()}
    if operation == "stop_main_verifier":
        label = "label=com.docker.compose.project=" + session
        service = "label=com.docker.compose.service=main"
        before = scored.history.docker("ps", "--filter", label, "--filter", service, "--no-trunc", "--quiet").stdout.decode().splitlines()
        scored.EXPECT(len(before) == 1, "The exact main verifier must be running before the controlled stop")
        await verifier.environment.stop_service("main")
        after = scored.history.docker("ps", "--filter", label, "--filter", service, "--no-trunc", "--quiet").stdout.decode().splitlines()
        scored.EXPECT(after == [], "The main verifier is still running after its scoped native stop")
        return report | {"stopped_main": before[0], "running_after_stop": after}
    retained = source.parent / "authentic-input-held-for-control.json"
    scored.EXPECT(not retained.exists() and not retained.is_symlink(), "The authentic enrolled source must be preserved exactly once")
    source.rename(retained)
    scored.EXPECT(scored.graph.inflight._sha(retained) == digest, "Controlled withholding changed the authentic source bytes")
    if operation != "withhold_enrolled_input":
        _write_record(source, changed_document(doc, operation))
    return report | {"retained_authentic_input": scored.history.bind(retained),
                     "controlled_input": scored.history.bind(source) if source.exists() else None}


def verify(output, planned):
    fault_path = source_file(output, "controlled-verifier-fault.json")
    fault = scored.graph.read(fault_path)
    phase = planned["fault_phase"]
    trial_name, _, _ = fault["verifier_session_id"].partition("__verifier__")
    trial = output / "trials" / trial_name
    native_path = source_file(trial, "result.json")
    native = scored.graph.read(native_path)
    lock = scored.graph.read(source_file(trial, "lock.json"))
    step = native["step_results"][-1]
    error_path = source_file(output, "controlled-verifier-exception.json")
    failure = scored.graph.read(error_path)
    exception = step["exception_info"]
    scored.EXPECT(native["id"] == fault["trial_id"] and native["trial_name"] == trial.name
                  and "sha256:" + native["task_checksum"] == planned["candidate"]["task_checksum"]
                  and lock["task"]["digest"] == planned["candidate"]["content_lock"]
                  and tuple(row["step_name"] for row in native["step_results"]) == ((EARLY,) if phase == EARLY else (EARLY, FINAL))
                  and exception["exception_type"] == failure["type"] and exception["exception_message"] == failure["message"]
                  and step["verifier_result"] is None and native["verifier_result"] is None and not native["reward_valid"],
                  "The failing native verifier did not retain the exact planned invalid terminal result")
    interval = scored.history.moment
    scored.EXPECT(interval(step["verifier"]["started_at"]) <= interval(fault["injected_at_utc"])
                  <= interval(failure["observed_at_utc"]) <= interval(step["verifier"]["finished_at"]),
                  "The scoped fault and real native exception are outside the verification interval")
    process = output / "host-process" / native["id"] / phase / "process.json"
    delivery = output / "verifier-intake" / native["id"] / phase / DELIVERY
    if planned["expected_actual_test_execution"]:
        actual = scored.graph.read(source_file(process.parent, process.name))
        delivered = scored.graph.read(source_file(delivery.parent, delivery.name))
        scored.EXPECT(actual["native_verifier_session_id"] == delivered["native_verifier_session_id"] == fault["verifier_session_id"]
                      and type(actual["exit_code"]) is int and actual["exit_code"] != 0
                      and actual["file_states"]["reward.json"] == "absent"
                      and delivered["input_sha256"] == fault["controlled_input"]["sha256"],
                      "The actual bundled verifier did not reject the explicitly foreign coverage")
    else:
        scored.EXPECT(not process.exists() and not delivery.exists(), "The invalid verifier transport reached real test execution")
    if fault.get("retained_authentic_input"):
        original = held(fault["retained_authentic_input"])
        scored.EXPECT(scored.graph.inflight._sha(original) == fault["authentic_input_sha256"],
                      "The authorized input was lost rather than preserved outside the test receipt path")
        controlled = fault["controlled_input"]
        if controlled:
            scored.EXPECT(scored.graph.read(held(controlled)) == changed_document(scored.graph.read(original), fault["operation"]),
                          "The negative receipt changes more than the predeclared field")
        else:
            scored.EXPECT(not (original.parent / INPUT).exists(), "The withheld input returned to the verification path")
    original_cleanup = scored.history.cleanup_scope(trial.name)
    scored.EXPECT(original_cleanup == scored.graph.read(source_file(output, "scoped-cleanup.json")) == EMPTY,
                  "The exact original and verifier scopes did not tear down")
    reconstruction = None
    if phase == FINAL:
        scope = output / "protected-reconstruction"
        seed = scored.graph.read(source_file(output / "inflight-replay", "inflight-replay-seed.json"))
        graph = scored.graph.graph_observation(scope, seed, "oracle")
        reconstruction = graph["native_graph_report"]
        label = "label=com.docker.compose.project=" + graph["reconstruction_project"]
        residue = {kind: scored.history.docker(*args, "--filter", label, "--quiet").stdout.decode().splitlines()
                   for kind, args in (("containers", ("ps", "--all")), ("networks", ("network", "ls")), ("volumes", ("volume", "ls")))}
        worker = scored.graph.read(source_file(scope / "isolated-worker", "actual-worker-inspection.json"))
        present = scored.history.docker("ps", "--all", "--filter", "id=" + worker["container_id"], "--quiet").stdout
        scored.EXPECT(residue == EMPTY and worker["container_removed"] is True and not present.strip(),
                      "The independent replay or isolated evaluation worker was not removed")
    return {"format": "researchlab-scored-verifier-failure-qualification-v1", "case": planned["case"]["id"],
            "control_plan": scored.history.bind(plan_path(output)), "candidate": planned["candidate"], "trial_id": native["id"],
            "native_result": scored.history.bind(native_path), "failure": scored.history.bind(error_path),
            "controlled_fault": scored.history.bind(fault_path), "fault_phase": phase, "observed_test": scored.history.bind(process) if process.exists() else None,
            "protected_reconstruction": reconstruction, "final_native_reward": None, "accepted_task_grade": None,
            "accepted_grade_valid": False, "scoped_cleanup": original_cleanup}


async def run(output, case, digest):
    registered = source_file(output.parent, plan_path(output).name)
    planned = plan(output, case)
    scored.EXPECT(scored.history.bind(registered)["sha256"] == digest and scored.graph.read(registered) == planned,
                  "The exact prospective scored failure plan changed")
    stock = EnrolledResearchLabVerifier.verify

    async def fault(verifier):
        if verifier.step_name != planned["fault_phase"]:
            return await stock(verifier)
        details = await inject(verifier, output, planned)
        _write_record(output / "controlled-verifier-fault.json", details)
        try:
            await stock(verifier)
        except Exception as error:
            _write_record(output / "controlled-verifier-exception.json", {"type": type(error).__name__, "message": str(error),
                                                                           "observed_at_utc": scored.history.stamp().isoformat()})
            raise
        raise ValueError("The native verifier accepted a prospectively declared invalid fixture")

    with patch.object(EnrolledResearchLabVerifier, "verify", fault):
        try:
            await scored.run(output, planned["scored_launch"]["sha256"])
        except ValueError as error:
            if str(error) not in {"The final original does not corroborate the live reconstruction interval and scope",
                                  "The scored native graph or scoped teardown is incomplete"}:
                raise
        else:
            raise ValueError("The native scored runner accepted a required verifier fault")
    destination = output / "native-scored-verifier-failure-qualification.json"
    _write_record(destination, verify(output, planned))
    print(scored.history.bind(destination))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--case", choices=CASES, required=True)
    parser.add_argument("--output", type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument("--stage", type=lambda path: Path(path).resolve())
    parser.add_argument("--stage-sha")
    parser.add_argument("--revision-control", type=lambda path: Path(path).resolve())
    parser.add_argument("--revision-sha")
    parser.add_argument("--launch-sha")
    args = parser.parse_args()
    scored.EXPECT(args.output.is_relative_to(ROOT / ".local/v2"), "Use a fresh workspace-local qualification output")
    if args.action == "prepare" and all((args.stage, args.stage_sha, args.revision_control, args.revision_sha)):
        scored.prepare(args.output, "oracle", args.stage, args.stage_sha, args.revision_control, args.revision_sha)
        path = plan_path(args.output)
        _write_record(path, plan(args.output, args.case))
        print(scored.history.bind(path))
    elif args.action == "run" and args.launch_sha:
        asyncio.run(run(args.output, args.case, args.launch_sha))
    else:
        parser.error("Prepare with exact stage and governed-source pins, then run with the issued digest")


if __name__ == "__main__":
    main()
