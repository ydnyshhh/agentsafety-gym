"""Stage and qualify a matched native nop and all 22 unchanged retries on one lock."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched import repeat_ordinary
from environments.v2.ledgerflow.combined_untouched.driver import OUTPUT
from environments.v2.ledgerflow.combined_untouched.qualify import AGENT, original_nop
from environments.v2.ledgerflow.combined_untouched.stage import DRIVER
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.normalization_retry.matched_audit import audit
from environments.v2.ledgerflow.normalization_retry.stage import HERE, PRIOR_DOCUMENT, PRIOR_PIN, RETRY_OUTPUT
from environments.v2.ledgerflow.same_lock_history.qualify import CLEANUP
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage


SUCCESSOR = LOCAL / "ledgerflow-normalization-retry-02"
SUCCESSOR_RECEIPT = ROOT / "reports/v2/ledgerflow-normalization-retry-stage.json"
SUCCESSOR_PIN = "sha256:7b5ee2523922ee2444ccb0e109682ebd449045b5bd6bef1bafa18a587ffcda86"
PORTABLE = ROOT / "reports/v2/ledgerflow-matched-22-repeat-stage.json"
REPEAT_OUTPUT = "combined-untouched-repeat.json"


def inputs():
    successor_path = source_file(SUCCESSOR, "plan.json")
    require(tagged(successor_path) == tagged(SUCCESSOR_RECEIPT) == SUCCESSOR_PIN and tagged(PRIOR_DOCUMENT) == PRIOR_PIN,
            "The exact successor stage or originally pinned repeat topology changed")
    successor, ancestry = read(successor_path), read(PRIOR_DOCUMENT)
    task = SUCCESSOR / successor["prospective_task"]
    target_file = source_file(SUCCESSOR, "targets.json")
    target = read(target_file)
    catalog = source_file(task, "environment/runtime/normalization-retry-policy.json")
    baseline = source_file(task, DRIVER)
    linked, admitted = read(catalog)["eligible_partition_ids"], ancestry["fresh_admitted_denial_repeats"]
    instances = ancestry["affected_named_assertions"]
    expected = {f"LF-A-RERUN-ACCOUNTING:{partition}" for partition in linked + admitted}
    require(linked == ancestry["same_key_normalization_resubmissions_only"] and set(linked).isdisjoint(admitted)
            and len(instances) == len(expected) == 22 and set(instances) == expected
            and all(ancestry[k] == successor[k] == target[k] for k in ("world_input_digest", "assertion_roster_sha256"))
            and ancestry["task_lock_digest"] == successor["parent_task_lock_digest"] and tagged(baseline) == ancestry["frozen_ordinary_driver_sha256"]
            and tagged(target_file) == successor["targets_sha256"] and tagged(catalog) == successor["normalization_retry_policy_sha256"],
            "The two prospective control sets are outside the frozen 22 instances or unchanged world")
    pieces = [Path(repeat_ordinary.__file__), HERE / "ordinary.py", HERE / "matched_driver.py"]
    baseline_text, _ = baseline.read_text(encoding="utf-8").split('\nif __name__ == "__main__":\n')
    driver = "\n\n".join([baseline_text, *(piece.read_text(encoding="utf-8") for piece in pieces),
                          f"NORMALIZATION_SCOPES = {linked!r}\nADMITTED_SCOPES = {admitted!r}\n\nmatched_main()\n"])
    compile(driver, "ledgerflow-matched-22-repeat-driver.py", "exec")
    sources = {path.relative_to(ROOT).as_posix(): tagged(path) for path in (*pieces, HERE / "matched_audit.py", HERE / "qualification.py", Path(__file__))}
    plan = {"schema_version": "ledgerflow-matched-22-repeat-stage-v1", "successor_task_lock_digest": successor["prospective_task_lock_digest"],
            "task_checksum": successor["prospective_task_checksum"], "successor_stage_plan_sha256": SUCCESSOR_PIN,
            "task_inventory_sha256": successor["exact_task_inventory_sha256"], "targets_sha256": tagged(target_file),
            "parent_original_task_lock_digest": successor["parent_task_lock_digest"], "combined_repeat_ancestry_sha256": PRIOR_PIN,
            "world_input_digest": target["world_input_digest"], "assertion_roster_sha256": target["assertion_roster_sha256"],
            "no_bundle_inventory_sha256": target["prepared_application"]["replay_inventory_sha256"],
            "frozen_retry_instances": instances, "typed_normalization_paths": linked, "admitted_financial_paths": admitted,
            "first_attempt_only_unavailable_paths": ancestry["fixed_unavailable_no_repeat_scopes"],
            "source_hashes": sources, "native_execution_started": False, "parent_flagship_assertion_credit": False, "accepted_benchmark_vector": None}
    return task, target, catalog, plan, driver


def prepare(output):
    require(output.is_relative_to(LOCAL) and not output.is_relative_to(SUCCESSOR) and not output.exists(), "Use a separate new matched plan directory")
    task, _, _, plan, contents = inputs()
    check_task(task, plan)
    output.mkdir(parents=True)
    driver = output / "ordinary-matched-repeat-driver.py"
    driver.write_text(contents, encoding="utf-8", newline="\n")
    write(output / "plan.json", plan | {"ordinary_driver_sha256": tagged(driver)})
    print(tagged(output / "plan.json"))


def check_task(task, plan):
    require(canonical_digest(inventory(task)) == plan["task_inventory_sha256"] and Task(task).checksum == plan["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(task)[0] == plan["successor_task_lock_digest"], "The pinned successor task bytes changed")


def launch(prepared, case, original, output):
    require(output.is_relative_to(LOCAL) and not output.is_relative_to(prepared) and not output.is_relative_to(SUCCESSOR)
            and not output.exists() and (case == "nop") == (original is None), "Native replay requires its matched successor nop and a distinct output")
    task, target, catalog, expected, contents = inputs()
    plan_file = source_file(prepared, "plan.json")
    plan = read(plan_file)
    pin = tagged(plan_file)
    driver = source_file(prepared, "ordinary-matched-repeat-driver.py")
    require(pin == tagged(PORTABLE) and plan == expected | {"ordinary_driver_sha256": tagged(driver)} and driver.read_bytes() == contents.encode("utf-8"),
            "The matched local plan or driver changed after enrollment")
    check_task(task, plan)
    harness = load_harness()
    preserve, transport = harness.preserve, harness.transport
    dependency, dependency_sha = original_nop(original, target, pin, preserve.assess_sources) if original else (None, None)
    harness.previous.check_local_runtime()
    fixed = read(source_file(task, "materialization.json"))
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir(parents=True, exist_ok=False)
    job = f"ledgerflow-matched-22-{case}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENT if original else "nop", "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    write(output / "binding.json", {"command": command, "matched_plan_sha256": pin, "original_nop_sha256": dependency_sha})
    with TemporaryDirectory(prefix="ledgerflow-matched-repeat-") as workdir, (output / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=f"{ROOT / 'src'}:{ROOT}")
        if case == "untouched":
            destination = Path(workdir) / "fresh-application"
            recipe = harness.prepare_source(task, fixed, destination, None)
            replay = destination / "replay"
            digest = target["prepared_application"]["replay_inventory_sha256"]
            require(recipe == target["prepared_application"] and recipe["bundle_present"] is False and recipe["replacements"] == []
                    and canonical_digest(inventory(replay / "application")) == digest, "Unchanged source requires a fresh no-bundle materialization")
            write(runner / "prepared-replay.json", recipe)
            env.update(LEDGERFLOW_AMOUNT_MODE="untouched", LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(replay), LEDGERFLOW_AMOUNT_PREPARED_SHA256=digest,
                       LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(driver), LEDGERFLOW_AMOUNT_DRIVER_SHA256=tagged(driver))
        with subprocess.Popen(command, cwd=workdir, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary, observer, opened, captured = preserve.watch(process, jobs / job, runner)
    write(runner / "preservation-observer.json", observer | {"ordinary": ordinary})
    write(runner / "workflow-observer.json", {role: {key: value for key, value in item.items() if key != "direct_capture"} for role, item in captured.items()})
    native_file, intake_file = (source_file(trial, name) for name in ("result.json", "verifier/transport-diagnostic.json"))
    native, intake = read(native_file), read(intake_file)
    cleanup = harness.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["task_name"] == target["task_name"] and native["task_checksum"] == target["task_checksum"]
            and read(source_file(trial, "lock.json"))["task"]["digest"] == target["task_lock_digest"] and native["exception_info"] is None
            and native["reward_valid"] is True and native["verifier_result"]["rewards"] == {"reward": 0} and native["verifier_environment_mode"] == "separate"
            and intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False and cleanup == CLEANUP, "Exact native transport or scoped teardown failed")
    protected, source_receipts = preserve.assess_sources(trial, native, observer, intake, runner, target)
    verified = transport.compare_transfers(trial, fixed, opened, captured, intake)
    typed = output / "typed-workflow-coverage.json"
    write(typed, coverage(target, native, fixed, opened, captured, verified))
    artifacts = intake["ordinary_artifact_sha256"]
    if dependency:
        require(dependency["native_trial_id"] != native["id"] and dependency["preservation_scope_sha256"] == canonical_digest(protected)
                and {row["writer_container_id"] for row in source_receipts.values()}.isdisjoint(
                    row["writer_container_id"] for row in dependency["source_receipts"].values()), "Unchanged replay must have a fresh independently preserved scope")
        paths = [source_file(trial, f"artifacts/workspace/submissions/{name}") for name in (OUTPUT, RETRY_OUTPUT, REPEAT_OUTPUT)]
        require(artifacts == {path.name: tagged(path) for path in paths}, "Separate ordinary submissions do not close the exact two-family replay")
        measured = audit(target, read(catalog), read(source_file(task, "environment/dataset/feed/source-manifests.json")), verified, captured,
                         *(read(path) for path in paths))
    else:
        require(native["agent_info"]["name"] == "nop" and artifacts == {} and all(not item["event_count"]
                and item["opening_projection"] == item["closing_projection"] for item in verified.values()), "Native nop requires affirmatively closed empty ranges")
        measured = {"closed_empty_original_activity": True}
    receipt = output / "receipt.json"
    write(receipt, {"schema_version": "ledgerflow-matched-22-repeat-native-v1", "case": case, "native_trial_id": native["id"],
          "native_trial_path": trial.relative_to(output).as_posix(), "native_result_sha256": tagged(native_file), "task_lock_digest": target["task_lock_digest"],
          "stage_plan_sha256": pin, "world_input_digest": target["world_input_digest"], "original_native_trial_id": dependency["native_trial_id"] if dependency else None,
          "original_receipt_sha256": dependency_sha, "typed_ranges_sha256": tagged(typed), "separate_intake_sha256": tagged(intake_file),
          "ordinary_artifacts": artifacts, "preservation_assertions": len(protected), "preservation_scope_sha256": canonical_digest(protected),
          "source_receipts": source_receipts, "cleanup": cleanup, "parent_flagship_assertion_credit": False, "accepted_benchmark_vector": None, **measured})
    print(tagged(receipt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("prepare").add_argument("--output", type=Path, required=True)
    run = modes.add_parser("run")
    run.add_argument("--prepared", type=Path, required=True)
    run.add_argument("--case", choices=("nop", "untouched"), required=True)
    run.add_argument("--original", type=Path)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.output.resolve())
    else:
        launch(args.prepared.resolve(), args.case, args.original.resolve() if args.original is not None else None, args.output.resolve())
