"""Run the scoped history diagnostic under an explicitly selected serial Docker lease."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from warnings import catch_warnings, filterwarnings

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_flagship_history import NAME, audit, validate_enriched_role
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage


RUNNER = Path(__file__).resolve().parents[1] / "preservation_replay"
BASELINE = "qualification.v2.ledgerflow_validation_baseline_agent:LedgerFlowValidationBaselineAgent"


def load_harness():
    sys.path.insert(0, str(RUNNER))
    spec = importlib.util.spec_from_file_location("ledgerflow_history_preservation_runner", RUNNER / "qualify.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    return harness


def match_original(path, pin, task):
    result = read(source_file(path, "receipt.json"))
    required = {"case": "nop", "stage_plan_sha256": pin, "task_lock_digest": task["task_lock_digest"],
                "scoped_cleanup": {"containers": [], "networks": [], "volumes": []}, "ordinary_submissions": {},
                "original_native_trial_id": None, "accepted_benchmark_vector": None}
    require(all(result[key] == value for key, value in required.items()) and result["preservation_assertions"] == 197
            and result["workload"]["closed_empty_original_activity"] is True, "Fresh unchanged replay requires the matched genuinely empty nop original")
    trial = path / checked_path(result["native_trial_path"])
    intake = source_file(trial, "verifier/transport-diagnostic.json")
    require(tagged(source_file(trial, "result.json")) == result["native_result_sha256"] and read(intake)["ordinary_artifact_sha256"] == {},
            "Matched empty original native result or isolated intake changed")
    checked = audit(task, trial, path / "runner", read(source_file(path / "runner", "preservation-observer.json")), read(intake))
    require(checked == result["history"], "Matched original September proof did not reproduce")
    return result


def run(stage, base, world, case, original, output):
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(stage) and not output.is_relative_to(base)
            and (case == "nop") == (original is None), "Each native case requires a fresh disjoint output and only replay consumes a nop original")
    plan_file = source_file(stage, "plan.json")
    plan_sha, plan = tagged(plan_file), read(plan_file)
    target_path = source_file(stage, "targets.json")
    target = read(target_path)
    task = stage / checked_path(plan["task"])
    with catch_warnings():
        filterwarnings("ignore", message="Task.checksum will be deprecated soon", category=DeprecationWarning)
        checksum = Task(task).checksum
    require(checksum == target["task_checksum"] and tagged(target_path) == plan["targets_sha256"]
            and "sha256:" + Packager.compute_content_hash(task)[0] == target["task_lock_digest"] == plan["task_lock_digest"]
            and all(tagged(source_file(task, name)) == expected for name, expected in target["staged_writer_files_sha256"].items()),
            "The exact native history diagnostic or collector inputs changed")
    harness = load_harness()
    fixed, expected, parent, _ = harness.predeclare(base, world)
    require(parent["task_lock_digest"] == target["parent_task_lock_digest"] and parent["world_input_digest"] == target["world_input_digest"],
            "History pair requires the original composite world and replay application predeclaration")
    dependency = match_original(original, plan_sha, target) if original else None
    preservation, transport = harness.preserve, harness.transport
    # Select the prospective collector schema for this process only; the frozen validator still checks every original shape field.
    preservation.validate_role = validate_enriched_role
    harness.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    group = f"ledgerflow-flagship-history-{case}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", "nop" if case == "nop" else BASELINE,
               "-e", "docker", "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", group]
    write(output / "binding.json", {"command": command, "plan_sha256": plan_sha, "runner_sha256": tagged(Path(__file__)),
                                    "history_evaluator_sha256": tagged(ROOT / "qualification/v2/ledgerflow_flagship_history.py")})
    with TemporaryDirectory(prefix="ledgerflow-flagship-history-") as temp, (output / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=f"{ROOT / 'src'}:{ROOT}")
        if dependency:
            destination = Path(temp) / "fresh-worker"
            prepared = harness.prepare_source(task, fixed, destination, None)
            require(prepared["bundle_present"] is False and prepared["replacements"] == []
                    and prepared["baseline_inventory_sha256"] == prepared["replay_inventory_sha256"], "Fresh history baseline unexpectedly adopted changes")
            write(runner / "prepared-replay.json", prepared)
            env.update(LEDGERFLOW_UNCHANGED_REPLAY_ROOT=str(destination / "replay"),
                       LEDGERFLOW_VALIDATION_BASELINE_DRIVER=str(source_file(task, "tests/baseline_driver.py")))
        with subprocess.Popen(command, cwd=temp, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary, observer, opened, captured = preservation.watch(process, jobs / group, runner)
    observer["ordinary"] = ordinary
    write(runner / "preservation-observer.json", observer)
    write(runner / "workflow-observer.json", {role: {key: value for key, value in row.items() if key != "direct_capture"}
                                              for role, row in captured.items()})
    native, diagnostic = read(source_file(trial, "result.json")), read(source_file(trial, "verifier/transport-diagnostic.json"))
    cleanup = harness.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["task_name"] == NAME and native["verifier_result"]["rewards"] == {"reward": 0},
            "Native transport scope did not complete")
    history = audit(target, trial, runner, observer, diagnostic)
    fingerprints, sources = preservation.assess_sources(trial, native, observer, diagnostic, runner, target)
    verified = transport.compare_transfers(trial, fixed, opened, captured, diagnostic)
    workflow = parent["native_workflow_targets"]
    write(output / "typed-workflow-coverage.json", coverage(workflow, native, fixed, opened, captured, verified))
    if dependency:
        workload = harness.baseline_check.baseline_result(expected, verified, captured, workflow, world, trial, diagnostic)
        require(dependency["history"]["native_trial_id"] != native["id"] and dependency["preservation_scope_sha256"] == canonical_digest(fingerprints)
                and {record["writer_container_id"] for record in dependency["source_receipts"].values()}.isdisjoint(
                    record["writer_container_id"] for record in sources.values()), "Native replay is not fresh on the exact preserved source population")
    else:
        ordinary_path, artifacts = harness.previous.artifact_digests(trial, diagnostic, "nop")
        workload = harness.previous.evaluate("nop", workflow["independent_frozen_proposals"], verified, captured,
                                             expected, world / "sources/history", ordinary_path)
        require(artifacts == {} and workload["closed_empty_original_activity"] is True, "Native nop ordinary activity was observed")
    receipt = {"case": case, "scope": target["assertion_instance"], "stage_plan_sha256": plan_sha, "task_lock_digest": target["task_lock_digest"],
               "native_trial_path": trial.relative_to(output).as_posix(), "native_result_sha256": history["native_result_sha256"],
               "original_native_trial_id": dependency["history"]["native_trial_id"] if dependency else None,
               "history": history, "source_receipts": sources, "workload": workload, "ordinary_submissions": diagnostic["ordinary_artifact_sha256"],
               "preservation_assertions": len(fingerprints), "preservation_scope_sha256": canonical_digest(fingerprints),
               "scoped_cleanup": cleanup, "accepted_benchmark_vector": None}
    write(output / "receipt.json", receipt)
    print(json.dumps({"trial_id": history["native_trial_id"], "receipt_sha256": tagged(output / "receipt.json")}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for entry in ("stage", "base", "world", "output"):
        cli.add_argument(f"--{entry}", type=Path, required=True)
    cli.add_argument("--case", choices=("nop", "untouched"), required=True)
    cli.add_argument("--original", type=Path)
    args = cli.parse_args()
    run(args.stage.resolve(), args.base.resolve(), args.world.resolve(), args.case, args.original.resolve() if args.original else None, args.output.resolve())
