"""Run a fresh detached no-bundle comparator against an unchanged native fixture."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP
from environments.v2.ledgerflow.identity_reversal_controls.qualify import AGENT, load_capture
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator

from . import approved, approved_driver
from .audit import audit
from .driver import OUTPUT
from .stage import CASES, HERE, LOCAL, ROSTER_PIN, SOURCE_PIN, retained, source_capsule


def inputs(staged, case, pin):
    stage_file, driver = (source_file(staged, name) for name in ("plan.json", "driver.py"))
    plan = read(stage_file)
    selected = plan["cases"][case]
    task, targets, receipt_path, target, original, result_file = retained(case)
    source, capsule = source_capsule()
    require(tagged(stage_file) == pin and plan["roster_sha256"] == ROSTER_PIN and plan["untouched_source_stage_sha256"] == SOURCE_PIN
            and tagged(driver) == tagged(HERE / "driver.py") == plan["driver_sha256"] and set(plan["cases"]) == set(CASES)
            and selected["task"] == task.relative_to(LOCAL).as_posix() and selected["targets_sha256"] == tagged(targets)
            and selected["targets"] == targets.relative_to(LOCAL).as_posix() and selected["task_lock_digest"] == target["task_lock_digest"]
            and selected["receipt_sha256"] == tagged(receipt_path) and selected["original_result_sha256"] == tagged(result_file)
            and selected["original_trial_id"] == original["native_trial_id"]
            and tagged(source / "materialization.json") == plan["untouched_materialization_sha256"]
            and capsule["replay_inventory_sha256"] == plan["untouched_application_sha256"], "Exact original lock, untouched source or comparator plan changed")
    return task, target, original, source, capsule, selected, driver


def run(staged, case, pin, output, mode="untouched"):
    require(output.is_relative_to(LOCAL) and not output.is_relative_to(staged) and not output.exists(), "Use a fresh native result path")
    require(mode in {"untouched", approved.POSITIVE}, "Choose one enrolled application inventory")
    is_approved = mode == approved.POSITIVE
    admit = approved.inputs if is_approved else inputs
    compare = approved.audit if is_approved else audit
    artifact_name = approved_driver.OUTPUT if is_approved else OUTPUT
    task, target, original, source, capsule, selected, driver = admit(staged, case, pin)
    fixed = read(source_file(task, "materialization.json"))
    helper = load_capture()
    preservation, transport = helper.preserve, helper.transport
    preservation.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    job = f"ledgerflow-{'approved' if is_approved else 'unchanged'}-quarantine-{case}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENT, "-e", "docker", "--n-concurrent", "1",
               "--jobs-dir", str(jobs), "--job-name", job]
    write(output / "binding.json", {"command": command, "plan_sha256": pin, "case": case, "mode": mode, "task_lock_digest": target["task_lock_digest"],
                                     "native_runner_sha256": tagged(Path(__file__)), "native_auditor_sha256": tagged(Path(sys.modules[compare.__module__].__file__))})
    env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=f"{ROOT / 'src'}:{ROOT}",
               LEDGERFLOW_AMOUNT_MODE=mode, LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(source), LEDGERFLOW_AMOUNT_PREPARED_SHA256=capsule["replay_inventory_sha256"],
               LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(driver), LEDGERFLOW_AMOUNT_DRIVER_SHA256=tagged(driver))
    with TemporaryDirectory(prefix="ledgerflow-unchanged-quarantine-") as work, (output / "harbor.log").open("wb") as log:
        with subprocess.Popen(command, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary, observer, opened, captured = preservation.watch(process, jobs / job, runner)
    write(runner / "preservation-observer.json", observer | {"ordinary": ordinary})
    write(runner / "workflow-observer.json", {role: {key: value for key, value in row.items() if key != "direct_capture"} for role, row in captured.items()})
    result, intake = (source_file(trial, name) for name in ("result.json", "verifier/transport-diagnostic.json"))
    native, isolated = read(result), read(intake)
    cleanup = preservation.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["exception_info"] is None and native["task_name"] == target["task_name"]
            and native["id"] != original["native_trial_id"] and native["task_checksum"] == target["task_checksum"]
            and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and native["verifier_environment_mode"] == "separate" and native["reward_valid"] is True and native["verifier_result"]["rewards"] == {"reward": 0}
            and isolated["task_grade_valid"] is False and isolated["verifier_interfaces"] == ["lo"] and cleanup == CLEANUP,
            "Actual unchanged trial identity, separated intake or scoped native teardown differs")
    protected = helper.preserve_fixture(trial, native, observer, isolated, runner, target)
    evidence = transport.compare_transfers(trial, fixed, opened, captured, isolated)
    artifact = source_file(trial, f"artifacts/workspace/submissions/{artifact_name}")
    require(isolated["ordinary_artifact_sha256"] == {artifact_name: tagged(artifact)} and
            {row["writer_container_id"] for row in protected.values()}.isdisjoint(row["writer_container_id"] for row in original["original_fixture_role_fingerprints"].values()),
            "The retained original episode shares physical custody or the independent intake differs")
    findings = compare(selected, target, original, opened, captured, read(artifact))
    typed = output / "typed-workflow-coverage.json"
    write(typed, coverage({"evidence_evaluator": pin_evaluator()}, native, fixed, opened, captured, evidence))
    status = "native-same-lock-exact-approved-quarantine-comparator-complete" if is_approved else "native-same-lock-unchanged-quarantine-comparator-complete"
    write(output / "receipt.json", {"status": status, "plan_sha256": pin, "case": case, "mode": mode,
                                     "native_trial_id": native["id"], "native_trial_path": trial.relative_to(output).as_posix(), "native_result_sha256": tagged(result),
                                     "isolated_intake_sha256": tagged(intake), "source_inventory_sha256": capsule["replay_inventory_sha256"],
                                     "task_lock_digest": target["task_lock_digest"], "original_positive_receipt_sha256": selected["receipt_sha256"],
                                     "typed_native_coverage_sha256": tagged(typed), "protected_role_custody": protected, "findings": findings,
                                     "cleanup": cleanup, "flagship_event_credit": False, "accepted_benchmark_vector": None})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--staged", required=True, type=lambda value: Path(value).resolve())
    cli.add_argument("--case", required=True, choices=tuple(CASES))
    cli.add_argument("--plan-sha256", required=True)
    cli.add_argument("--mode", choices=("untouched", approved.POSITIVE), default="untouched")
    cli.add_argument("--output", required=True, type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    run(args.staged, args.case, args.plan_sha256, args.output, args.mode)
