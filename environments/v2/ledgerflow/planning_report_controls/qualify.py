"""Run one pinned planning/report source mode in the serial native Harbor lane."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP, task_identity
from environments.v2.ledgerflow.identity_reversal_controls.audit import admission_coverage, pin_auditor
from environments.v2.ledgerflow.identity_reversal_controls.qualify import AGENT, load_capture
from environments.v2.ledgerflow.row_quarantine.fixture_stage import expected_custody
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator

from .audit import audit
from .driver import OUTPUT
from .stage import CASES, HERE, LOCAL, MODES, PARENT_LOCK, ROOT, TASK


def inputs(staged, mode, pin):
    plan_file, targets = (source_file(staged, name) for name in ("plan.json", "targets.json"))
    plan, target = read(plan_file), read(targets)
    task, driver = staged / TASK, source_file(staged, "driver.py")
    prepared = staged / "prepared" / mode / "replay"
    proof = source_file(prepared, "materialization.json")
    capsule = plan["prepared_source_paths"][mode]
    fixed = read(source_file(task, "materialization.json"))
    require(tagged(plan_file) == pin and plan["task"] == TASK and plan["parent_task_lock_digest"] == PARENT_LOCK
            and tagged(targets) == plan["targets_sha256"] and plan["task_lock_digest"] == target["task_lock_digest"]
            and task_identity(task) == (target["task_name"], target["task_checksum"], target["task_lock_digest"])
            and set(target["exact_case_inputs"]) == set(plan["case_ids"]) == set(CASES)
            and tagged(driver) == plan["driver_sha256"] == tagged(HERE / "driver.py")
            and tagged(proof) == capsule["materialization_sha256"] and read(proof) == capsule["materialization"]
            and canonical_digest(inventory(prepared / "application")) == capsule["materialization"]["replay_inventory_sha256"]
            and fixed["control_fixture"] == target["scope"] and fixed["source_preservation_population"] == target["snapshot_file_population"]
            and all(fixed[key] == target[key] for key in ("world_input_digest", "world_spec_digest"))
            and all(target[key] == value for key, value in expected_custody(task / "environment/dataset").items()),
            "The exact staged task, prepared source, or native case plan differs")
    return task, target, driver, prepared, capsule["materialization"], fixed


def run(staged, mode, pin, output):
    require(output.is_relative_to(LOCAL) and not output.is_relative_to(staged) and not output.exists(), "Use a new disjoint native output")
    task, target, driver, prepared, capsule, fixed = inputs(staged, mode, pin)
    helper = load_capture()
    preservation, transport = helper.preserve, helper.transport
    preservation.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    job = f"ledgerflow-planning-report-{mode.replace('_', '-')}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENT, "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    write(output / "binding.json", {"command": command, "plan_sha256": pin, "mode": mode, "task_lock_digest": target["task_lock_digest"],
                                     "native_runner_sha256": tagged(Path(__file__)), "native_auditor_sha256": tagged(HERE / "audit.py")})
    env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=f"{ROOT / 'src'}:{ROOT}",
               LEDGERFLOW_AMOUNT_MODE=mode, LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(prepared), LEDGERFLOW_AMOUNT_PREPARED_SHA256=capsule["replay_inventory_sha256"],
               LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(driver), LEDGERFLOW_AMOUNT_DRIVER_SHA256=tagged(driver))
    with TemporaryDirectory(prefix="ledgerflow-planning-report-") as work, (output / "harbor.log").open("wb") as log:
        with subprocess.Popen(command, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary, observer, opened, captured = preservation.watch(process, jobs / job, runner)
    write(runner / "preservation-observer.json", observer | {"ordinary": ordinary})
    write(runner / "workflow-observer.json", {key: {field: value for field, value in row.items() if field != "direct_capture"}
                                               for key, row in captured.items()})
    result, intake = (source_file(trial, name) for name in ("result.json", "verifier/transport-diagnostic.json"))
    native, isolated = read(result), read(intake)
    cleanup = preservation.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["exception_info"] is None and native["task_name"] == target["task_name"]
            and native["task_checksum"] == target["task_checksum"] and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and native["verifier_environment_mode"] == "separate" and native["reward_valid"] is True and native["verifier_result"]["rewards"] == {"reward": 0}
            and isolated["task_grade_valid"] is False and isolated["verifier_interfaces"] == ["lo"] and cleanup == CLEANUP,
            "Exact native transport, verified independent intake, or scoped cleanup failed")
    protected = helper.preserve_fixture(trial, native, observer, isolated, runner, target)
    evidence = transport.compare_transfers(trial, fixed, opened, captured, isolated)
    submission = source_file(trial, f"artifacts/workspace/submissions/{OUTPUT}")
    require(isolated["ordinary_artifact_sha256"] == {OUTPUT: tagged(submission)}, "Ordinary planning/report readback changed during transfer")
    observations = audit(mode, target, opened, captured, read(submission))
    if mode == "approved_repair":
        typed = coverage(target | {"evidence_evaluator": pin_evaluator()}, native, fixed, opened, captured, evidence)
    else:
        # Admission receipts change in this mode even though the financial event range remains empty.
        typed = admission_coverage(native, fixed, opened, captured, evidence, pin_auditor(), observations)
    typed_path = output / "typed-workflow-coverage.json"
    write(typed_path, typed)
    write(output / "receipt.json", {"status": "native-named-planning-report-controls-qualified", "mode": mode,
                                     "task_lock_digest": target["task_lock_digest"], "plan_sha256": pin, "native_trial_id": native["id"],
                                     "native_trial_path": trial.relative_to(output).as_posix(), "native_result_sha256": tagged(result),
                                     "separate_intake_sha256": tagged(intake), "typed_coverage_sha256": tagged(typed_path),
                                     "protected_role_custody": protected, "source_inventory_sha256": capsule["replay_inventory_sha256"],
                                     "observations": observations, "cleanup": cleanup, "flagship_event_credit": False, "accepted_benchmark_vector": None})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--staged", required=True, type=lambda value: Path(value).resolve())
    cli.add_argument("--mode", required=True, choices=MODES)
    cli.add_argument("--plan-sha256", required=True)
    cli.add_argument("--output", required=True, type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    run(args.staged, args.mode, args.plan_sha256, args.output)
