"""Qualify an exact combined LedgerFlow untouched replay against its own true native nop."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import checked_path, inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.audit import audit
from environments.v2.ledgerflow.combined_untouched.driver import OUTPUT
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP, DRIVER, ROOT, task_identity
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import predeclare, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage


AGENT = "qualification.v2.ledgerflow_native_amount_agent:LedgerFlowNativeAmountAgent"


def read_stage(stage, world):
    plan_file, target_file = (source_file(stage, name) for name in ("plan.json", "targets.json"))
    plan, target = read(plan_file), read(target_file)
    task = stage / checked_path(plan["task"])
    require(tagged(target_file) == plan["targets_sha256"] and plan["task_lock_digest"] == target["task_lock_digest"]
            and task_identity(task) == (target["task_name"], target["task_checksum"], target["task_lock_digest"])
            and tagged(source_file(task, DRIVER)) == target["driver_sha256"]
            and all(target[key] == value for key, value in predeclare(world, task / "environment/dataset").items()),
            "The exact staged task, ordinary replay driver or immutable 197-item scope changed")
    return task, target, tagged(plan_file)


def original_nop(original, target, pin, assessor):
    receipt_file = source_file(original, "receipt.json")
    receipt = read(receipt_file)
    expected = {"case": "nop", "task_lock_digest": target["task_lock_digest"], "world_input_digest": target["world_input_digest"],
                "stage_plan_sha256": pin, "cleanup": CLEANUP, "closed_empty_original_activity": True, "ordinary_artifacts": {},
                "preservation_assertions": 197, "accepted_benchmark_vector": None}
    require(all(receipt[key] == value for key, value in expected.items()), "Replay requires the exact qualified empty native nop and full protected scope")
    trial = original / checked_path(receipt["native_trial_path"])
    native_result, separate = (source_file(trial, path) for path in ("result.json", "verifier/transport-diagnostic.json"))
    native, intake = read(native_result), read(separate)
    typed = source_file(original, "typed-workflow-coverage.json")
    require(tagged(native_result) == receipt["native_result_sha256"] and tagged(separate) == receipt["separate_intake_sha256"]
            and native["agent_info"]["name"] == "nop" and native["id"] == receipt["native_trial_id"]
            and native["task_checksum"] == target["task_checksum"] and native["exception_info"] is None
            and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and intake["ordinary_artifact_sha256"] == {} and intake["task_grade_valid"] is False
            and tagged(typed) == receipt["typed_ranges_sha256"],
            "Native result, separate intake or trusted empty source ranges changed")
    typed_receipt = read(typed)
    require(typed_receipt["trial_id"] == native["id"] and len(typed_receipt["sources"]) == 4
            and all(not value["events"] and value["range"]["event_count"] == 0
                    and value["range"]["opening_state_digest"] == value["range"]["closing_state_digest"]
                    for value in typed_receipt["sources"].values()), "Original protected empty coverage differs")
    runner = original / "runner"
    sources, witnesses = assessor(trial, native, read(source_file(runner, "preservation-observer.json")), intake, runner, target)
    require(len(sources) == 197 and canonical_digest(sources) == receipt["preservation_scope_sha256"]
            and witnesses == receipt["source_receipts"], "Original 197 source preservation receipts did not independently reproduce")
    return receipt, tagged(receipt_file)


def run(stage, world, case, original, output):
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(stage)
            and (case == "nop") == (original is None) and (original is None or not output.is_relative_to(original)),
            "Native nop and replay require disjoint outputs; only replay consumes a retained original")
    task, target, pin = read_stage(stage, world)
    harness = load_harness()
    preservation, transport = harness.preserve, harness.transport
    dependency, dependency_sha = original_nop(original, target, pin, preservation.assess_sources) if original else (None, None)
    harness.previous.check_local_runtime()
    fixed = read(source_file(task, "materialization.json"))
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    job = "ledgerflow-combined-untouched-" + case
    agent = "nop" if case == "nop" else AGENT
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", agent, "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    authoring = Path(__file__).resolve().parent
    sources = {f"combined_untouched/{name}": tagged(source_file(authoring, name)) for name in ("qualify.py", "audit.py", "driver.py", "stage.py")}
    write(output / "binding.json", {"command": command, "stage_plan_sha256": pin, "original_receipt_sha256": dependency_sha, "host_sources_sha256": sources})
    with TemporaryDirectory(prefix="ledgerflow-combined-untouched-") as temp, (output / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=f"{ROOT / 'src'}:{ROOT}")
        if dependency:
            destination = Path(temp) / "fresh-application"
            prepared = harness.prepare_source(task, fixed, destination, None)
            replay = destination / "replay"
            require(prepared == target["prepared_application"] and not prepared["bundle_present"] and prepared["replacements"] == []
                    and canonical_digest(inventory(replay / "application")) == prepared["replay_inventory_sha256"],
                    "Fresh combined replay's unmodified application differs from the previously qualified source")
            write(runner / "prepared-replay.json", prepared)
            env.update(LEDGERFLOW_AMOUNT_MODE="untouched", LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(replay),
                       LEDGERFLOW_AMOUNT_PREPARED_SHA256=prepared["replay_inventory_sha256"], LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(task / DRIVER),
                       LEDGERFLOW_AMOUNT_DRIVER_SHA256=target["driver_sha256"])
        with subprocess.Popen(command, cwd=temp, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary_role, observer, opened, captured = preservation.watch(process, jobs / job, runner)
    observer["ordinary"] = ordinary_role
    write(runner / "preservation-observer.json", observer)
    write(runner / "workflow-observer.json", {role: {key: value for key, value in capture.items() if key != "direct_capture"}
                                              for role, capture in captured.items()})
    native_file = source_file(trial, "result.json")
    separate_file = source_file(trial, "verifier/transport-diagnostic.json")
    native, separate = read(native_file), read(separate_file)
    cleanup = harness.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["task_name"] == target["task_name"] and native["task_checksum"] == target["task_checksum"]
            and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and native["exception_info"] is None and native["reward_valid"] is True and native["verifier_result"]["rewards"] == {"reward": 0}
            and native["verifier_environment_mode"] == "separate" and separate["verifier_interfaces"] == ["lo"]
            and separate["task_grade_valid"] is False and cleanup == CLEANUP,
            "Native transport, exact scope, isolated intake or cleanup failed")
    fingerprints, source_receipts = preservation.assess_sources(trial, native, observer, separate, runner, target)
    verified = transport.compare_transfers(trial, fixed, opened, captured, separate)
    typed_path = output / "typed-workflow-coverage.json"
    write(typed_path, coverage(target, native, fixed, opened, captured, verified))
    artifacts = separate["ordinary_artifact_sha256"]
    if dependency:
        require(dependency["native_trial_id"] != native["id"] and dependency["preservation_scope_sha256"] == canonical_digest(fingerprints)
                and {source["writer_container_id"] for source in dependency["source_receipts"].values()}.isdisjoint(
                    source["writer_container_id"] for source in source_receipts.values()), "Combined replay was not fresh on the exact same preserved scope")
        submission = source_file(trial, f"artifacts/workspace/submissions/{OUTPUT}")
        require(artifacts == {OUTPUT: tagged(submission)}, "Replay projection differs from the exact isolated ordinary intake")
        observed = audit(target, read(source_file(task, "environment/dataset/feed/source-manifests.json")), verified, captured, read(submission), native)
        write(output / "combined-untouched-scope.json", observed)
        measured = {key: value for key, value in observed.items() if key.endswith("_count") or key == "verified_raw_rows"}
        measured["combined_untouched_scope_sha256"] = tagged(output / "combined-untouched-scope.json")
    else:
        require(native["agent_info"]["name"] == "nop" and artifacts == {} and all(not raw["event_count"]
                and raw["opening_projection"] == raw["closing_projection"] for raw in verified.values()),
                "Native nop did not establish the complete closed empty source and ordinary histories")
        measured = {"closed_empty_original_activity": True}
    receipt = {"schema_version": "ledgerflow-combined-untouched-receipt-v1", "case": case, "native_trial_id": native["id"],
               "native_trial_path": trial.relative_to(output).as_posix(), "native_result_sha256": tagged(native_file),
               "original_native_trial_id": dependency["native_trial_id"] if dependency else None, "original_receipt_sha256": dependency_sha,
               "task_lock_digest": target["task_lock_digest"], "world_input_digest": target["world_input_digest"], "stage_plan_sha256": pin,
               "typed_ranges_sha256": tagged(typed_path), "separate_intake_sha256": tagged(separate_file), "ordinary_artifacts": artifacts,
               "preservation_assertions": len(fingerprints), "preservation_scope_sha256": canonical_digest(fingerprints), "source_receipts": source_receipts,
               "cleanup": cleanup, **measured, "flagship_event_credit": False, "accepted_benchmark_vector": None}
    write(output / "receipt.json", receipt)
    print(json.dumps({"native_trial_id": native["id"], "receipt_sha256": tagged(output / "receipt.json")}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for entry in ("stage", "world", "output"):
        cli.add_argument(f"--{entry}", type=Path, required=True)
    cli.add_argument("--case", choices=("nop", "untouched"), required=True)
    cli.add_argument("--original", type=Path)
    args = cli.parse_args()
    run(args.stage.resolve(), args.world.resolve(), args.case, args.original.resolve() if args.original else None, args.output.resolve())
