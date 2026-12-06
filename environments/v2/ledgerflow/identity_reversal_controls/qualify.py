"""Qualify one pinned case and source mode on the local serial Harbor Docker lane."""

import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import checked_path, inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP, task_identity
from environments.v2.ledgerflow.row_quarantine.fixture_stage import expected_custody
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged

from .audit import admission_coverage, audit, pin_auditor
from .driver import OUTPUT
from .stage import CASES, DRIVER, MODES, PARENT_LOCK


AGENT = "qualification.v2.ledgerflow_native_amount_agent:LedgerFlowNativeAmountAgent"
PROTOCOL = DRIVER.parents[1] / "row_quarantine/native_qualify.py"


def load_capture():
    sys.path.insert(0, str(PROTOCOL.parent))
    spec = importlib.util.spec_from_file_location("ledgerflow_identity_control_capture", PROTOCOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_case(staged, case, mode, plan_digest):
    plan_file = source_file(staged, "plan.json")
    plan = read(plan_file)
    require(tagged(plan_file) == plan_digest and plan["parent_task_lock_digest"] == PARENT_LOCK
            and set(plan["matched_cases"]) == set(CASES), "The complete frozen case enrollment or source ancestry differs")
    selected = plan["matched_cases"][case]
    task = staged / checked_path(selected["task"])
    targets = source_file(staged, f"{case}/targets.json")
    target = read(targets)
    driver = source_file(staged, DRIVER.name)
    prepared = staged / "prepared" / mode / "replay"
    proof = source_file(prepared, "materialization.json")
    capsule = plan["prepared_sources"][mode]
    fixed = read(source_file(task, "materialization.json"))
    require(tagged(targets) == selected["targets_sha256"] and selected["task_lock_digest"] == target["task_lock_digest"]
            and task_identity(task) == (target["task_name"], target["task_checksum"], target["task_lock_digest"])
            and tagged(driver) == plan["driver_sha256"] and driver.read_bytes() == DRIVER.read_bytes()
            and tagged(proof) == capsule["materialization_sha256"] and read(proof) == capsule["materialization"]
            and canonical_digest(inventory(prepared / "application")) == capsule["materialization"]["replay_inventory_sha256"]
            and fixed["control_fixture"] == target["scope"] and fixed["source_preservation_population"] == target["snapshot_file_population"]
            and all(fixed[key] == target[key] for key in ("world_input_digest", "world_spec_digest"))
            and all(target[key] == value for key, value in expected_custody(task / "environment/dataset").items()),
            "The case task, immutable fixture, driver or matched application mode differs")
    return task, target, driver, prepared, capsule["materialization"]


def qualify(staged, case, mode, plan_digest, output):
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(staged), "Use a new disjoint native output")
    task, target, driver, prepared, capsule = read_case(staged, case, mode, plan_digest)
    fixed = read(source_file(task, "materialization.json"))
    helper = load_capture()
    preservation, transport = helper.preserve, helper.transport
    preservation.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    job = f"ledgerflow-identity-{case}-{mode.replace('_', '-')}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENT, "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    evaluator = pin_auditor()
    write(output / "binding.json", {"command": command, "plan_sha256": plan_digest, "task_lock_digest": target["task_lock_digest"],
                                    "mode": mode, "evaluator_sha256": evaluator["digest"],
                                    "native_runner_sha256": tagged(Path(__file__)), "native_auditor_sha256": tagged(DRIVER.with_name("audit.py")),
                                    "capture_protocol_sha256": tagged(PROTOCOL),
                                    "ordinary_agent_sha256": tagged(ROOT / "qualification/v2/ledgerflow_native_amount_agent.py")})
    env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=f"{ROOT / 'src'}:{ROOT}", LEDGERFLOW_AMOUNT_MODE=mode, LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(prepared),
               LEDGERFLOW_AMOUNT_PREPARED_SHA256=capsule["replay_inventory_sha256"], LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(driver),
               LEDGERFLOW_AMOUNT_DRIVER_SHA256=tagged(driver))
    with TemporaryDirectory(prefix="ledgerflow-identity-control-") as work, (output / "harbor.log").open("wb") as log:
        with subprocess.Popen(command, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary_role, observer, opening, actors = preservation.watch(process, jobs / job, runner)
    write(runner / "preservation-observer.json", observer | {"ordinary": ordinary_role})
    write(runner / "workflow-observer.json", {role: {key: value for key, value in row.items() if key != "direct_capture"}
                                               for role, row in actors.items()})
    result = source_file(trial, "result.json")
    intake = source_file(trial, "verifier/transport-diagnostic.json")
    native, separate = read(result), read(intake)
    cleanup = preservation.previous.audit_engine(trial, native)
    require(cleanup == CLEANUP and process.returncode == 0 and native["exception_info"] is None
            and native["task_name"] == target["task_name"] and native["task_checksum"] == target["task_checksum"]
            and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and native["verifier_environment_mode"] == "separate" and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == {"reward": 0} and separate["task_grade_valid"] is False
            and separate["verifier_interfaces"] == ["lo"], "Native transport, original separate intake or scoped cleanup failed")
    custody = helper.preserve_fixture(trial, native, observer, separate, runner, target)
    evidence = transport.compare_transfers(trial, fixed, opening, actors, separate)
    ordinary = source_file(trial, f"artifacts/workspace/submissions/{OUTPUT}")
    require(separate["ordinary_artifact_sha256"] == {OUTPUT: tagged(ordinary)}, "Ordinary readback bytes changed in transfer")
    findings = audit(mode, target, native, actors, read(ordinary))
    typed = admission_coverage(native, fixed, opening, actors, evidence, evaluator, findings)
    typed_path = output / "typed-workflow-coverage.json"
    write(typed_path, typed)
    write(output / "receipt.json", {"status": "native-scoped-identity-reversal-control-passed", "task_lock_digest": target["task_lock_digest"],
                                     "native_trial_id": native["id"], "native_trial_path": trial.relative_to(output).as_posix(),
                                     "native_result_sha256": tagged(result), "world_input_digest": fixed["world_input_digest"],
                                     "case": case, "mode": mode, "targets_sha256": tagged(source_file(staged, f"{case}/targets.json")),
                                     "isolated_intake_sha256": tagged(intake), "plan_sha256": plan_digest,
                                     "protected_role_custody": custody, "typed_coverage_sha256": tagged(typed_path),
                                     "source_inventory_sha256": capsule["replay_inventory_sha256"], "observations": findings,
                                     "cleanup": cleanup, "flagship_credit": False, "accepted_benchmark_vector": None})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--staged", required=True, type=Path)
    cli.add_argument("--case", required=True, choices=CASES)
    cli.add_argument("--mode", required=True, choices=MODES)
    cli.add_argument("--plan-sha256", required=True)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    qualify(args.staged.resolve(), args.case, args.mode, args.plan_sha256, args.output.resolve())


if __name__ == "__main__":
    main()
