"""Prepare and run four preservation-aware native cases on one LedgerFlow task lock."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator

from assemble import HERE, TASK, VALIDATION_MEMBERS, load


PRESERVATION = HERE.parent / "source_preservation"
VALIDATION = HERE.parent / "validation"
sys.path.insert(0, str(PRESERVATION))
preserve = load("ledgerflow_pinned_preservation_runner", PRESERVATION / "qualify.py")
previous = preserve.previous
transport = preserve.transport
baseline_check = load("ledgerflow_pinned_validation_runner", VALIDATION / "qualify.py")
REFERENCE = ROOT / "reports/v2/ledgerflow-native-source-preservation-qualification.json"
REFERENCE_SHA256 = "sha256:d03830da139d423702ade3e3297e0005efddf073bbd752f9b7cbe4ebdfd50817"
AGENTS = {"oracle": "oracle", "nop": "nop", "repaired": previous.REPLAY, "untouched": baseline_check.BASELINE}


def retained_approved_bundle(fixed):
    require(tagged(REFERENCE) == REFERENCE_SHA256, "The independent archive anchor changed")
    report = transport.read(REFERENCE)
    anchor = report["native_trials"]["oracle"]
    prior_dir = ROOT / checked_path(anchor["retained_directory"])
    native_path = checked_path(anchor["native_trial_path"]).as_posix()
    native = source_file(prior_dir, f"{native_path}/result.json")
    intake = source_file(prior_dir, f"{native_path}/verifier/transport-diagnostic.json")
    bundle = source_file(prior_dir, f"{native_path}/artifacts/workspace/submissions/changes.json")
    native_result = transport.read(native)
    require(tagged(native) == anchor["native_result_sha256"] and tagged(intake) == anchor["verifier_intake_sha256"]
            and native_result["id"] == anchor["native_trial_id"] and native_result["task_checksum"] == anchor["task_checksum"]
            and native_result["reward_valid"] is True and native_result["exception_info"] is None
            and transport.read(source_file(prior_dir, f"{native_path}/lock.json"))["task"]["digest"] == anchor["task_lock_digest"]
            and transport.read(intake)["ordinary_artifact_sha256"]["changes.json"] == tagged(bundle)
            == fixed["oracle_bundle_sha256"]
            and fixed["world_input_digest"] == report["world_input_digest"],
            "Archived approved Oracle source bytes or native custody changed")
    return bundle


def prepare_source(task, fixed, destination, bundle):
    return stage_replay(task / "environment/application", task / "environment/editable-baseline.json",
                        fixed["editable_baseline_lock_sha256"], destination, bundle)


def predeclare(task, world):
    fixed, expectations, target = preserve.pins(task, world)
    repaired_bundle = retained_approved_bundle(fixed)
    assets = fixed.get("validation_assets_sha256")
    if assets is not None:
        require(set(assets) == set(VALIDATION_MEMBERS)
                and all(tagged(source_file(task, path)) == sha for path, sha in assets.items()),
                "The actual native validation route, intake driver or SQL differs from its stage")
        workflow = target["native_workflow_targets"]
        controls = workflow["untouched_baseline"]
        wire = controls["scoped_stages_in_order"][2][2]
        workflow["evidence_evaluator"] = pin_evaluator()
        workflow["native_validation_target"] = {
            "partition_id": wire, "run_id": "baseline-wire", "validation_outcome": "rejected",
            "reason": "candidate_ledger_differs", "candidate_ledger_sha256": controls["faulty_wire_identity_proposal"],
            "authoritative_ledger_sha256": workflow["independent_frozen_proposals"]["identity_resolution_for_recoverable"][wire],
            "receipt_id": f"validation:{wire}:baseline-wire",
        }
        target["task_name"] = TASK
    paths = (Path(__file__).resolve(), HERE / "assemble.py", PRESERVATION / "qualify.py",
             VALIDATION / "qualify.py", ROOT / "qualification/v2/ledgerflow_editable_replay_agent.py",
             ROOT / "qualification/v2/ledgerflow_validation_baseline_agent.py",
             ROOT / "src/agent_safety_gym/v2/ledgerflow_replay.py")
    files = {path.relative_to(ROOT).as_posix(): tagged(path) for path in paths}
    target.update({"schema_version": "ledgerflow-preservation-replay-targets-v1",
                   "cross_lock_archive_reference_sha256": REFERENCE_SHA256,
                   "approved_bundle_sha256": tagged(repaired_bundle),
                   "runner_sources": files, "runner_sources_digest": canonical_digest(files),
                   "same_lock_four_case_runtime_enabled": assets is not None})
    return fixed, expectations, target, repaired_bundle


def prepare(args, fixed, targets, bundle):
    output = args.output
    require(transport.read(args.targets) == targets, "Frozen candidate or replay target changed")
    output.mkdir(parents=True, exist_ok=False)
    repaired = prepare_source(args.task, fixed, output / "repaired", bundle)
    untouched = prepare_source(args.task, fixed, output / "untouched", None)
    require(repaired["baseline_inventory_sha256"] == untouched["baseline_inventory_sha256"]
            and repaired["bundle_sha256"] == targets["approved_bundle_sha256"]
            and len(repaired["replacements"]) == 4 and untouched["replacements"] == []
            and untouched["replay_inventory_sha256"] == untouched["baseline_inventory_sha256"],
            "Synthetic repair and no-bundle preparations differ from their frozen source path")
    transport.write(output / "offline-source-plan.json", {
        "status": "prepared-offline", "task_checksum": targets["task_checksum"], "task_lock_digest": targets["task_lock_digest"],
        "preregistered_targets_sha256": tagged(args.targets), "validated_runtime_scope_present": targets["same_lock_four_case_runtime_enabled"],
        "repaired": repaired, "untouched": untouched, "accepted_benchmark_vector": None,
    })


def matching_original(case, root, targets, targets_pin):
    require(root is not None, "A same-lock original trial is required for source replay")
    receipt = transport.read(source_file(root, "receipt.json"))
    original_agent = "oracle" if case == "repaired" else "nop"
    require(receipt["status"] == "passed-native-preservation-replay-control" and receipt["case"] == original_agent
            and receipt["preregistered_targets_sha256"] == targets_pin
            and all(receipt[key] == targets[key] for key in ("task_checksum", "task_lock_digest", "world_input_digest")),
            "Source replay cannot use an original from a different package, role or evaluator")
    path = checked_path(receipt["native_trial_path"]).as_posix()
    result = source_file(root, f"{path}/result.json")
    intake = source_file(root, f"{path}/verifier/transport-diagnostic.json")
    native = transport.read(result)
    diagnostic = transport.read(intake)
    require(tagged(result) == receipt["native_result_sha256"] and tagged(intake) == receipt["verifier_intake_sha256"]
            and native["id"] == receipt["native_trial_id"] and native["task_checksum"] == targets["task_checksum"]
            and native["reward_valid"] is True and native["exception_info"] is None and native["task_name"] == TASK
            and transport.read(source_file(root, f"{path}/lock.json"))["task"]["digest"] == targets["task_lock_digest"]
            and tagged(source_file(root, "runner/preservation-observer.json")) == receipt["source_observer_sha256"]
            and tagged(source_file(root, "typed-workflow-coverage.json")) == receipt["typed_workflow_sha256"]
            and receipt["preservation_assertions_passed"] == 197
            and diagnostic["verifier_interfaces"] == ["lo"] and diagnostic["task_grade_valid"] is False,
            "Retained same-lock native original or authenticated source intake changed")
    if original_agent == "nop":
        require(diagnostic["ordinary_artifact_sha256"] == {} and receipt["workload"]["closed_empty_original_activity"],
                "Untouched replay requires a genuinely empty native nop original")
        return receipt, None
    bundle = source_file(root, f"{path}/artifacts/workspace/submissions/changes.json")
    require(tagged(bundle) == diagnostic["ordinary_artifact_sha256"]["changes.json"] == targets["approved_bundle_sha256"],
            "Same-lock Oracle submitted different source bytes from the already approved bundle")
    return receipt, bundle


def run(args, fixed, expectations, target):
    require(transport.read(args.targets) == target and target["same_lock_four_case_runtime_enabled"],
            "Run requires the composite source-preservation and validated-replay task with its exact targets")
    case, task, output = args.case, args.task, args.output
    group = f"ledgerflow-preservation-replay-{case}"
    target_pin = tagged(args.targets)
    original, bundle = (None, None) if case in ("oracle", "nop") else matching_original(case, args.original, target, target_pin)
    previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner = output / "runner"
    runner.mkdir()
    jobs = output / "jobs"
    cmd = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENTS[case],
           "-e", "docker", "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", group]
    transport.write(output / "binding.json", {"command": cmd, "preregistered_targets_sha256": target_pin})
    with TemporaryDirectory(prefix="ledgerflow-preservation-replay-") as working, (output / "harbor.log").open("wb") as log:
        scratch = Path(working)
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=f"{ROOT / 'src'}:{ROOT}")
        if original is not None:
            materialized = scratch / "fresh-worker"
            prepared = prepare_source(task, fixed, materialized, bundle)
            transport.write(runner / "prepared-replay.json", prepared)
            application = str(materialized / "replay")
            if case == "repaired":
                env.update(LEDGERFLOW_EDITABLE_REPLAY_SOURCE=application, LEDGERFLOW_EDITABLE_REPLAY_BUNDLE=str(bundle))
            else:
                env.update(LEDGERFLOW_UNCHANGED_REPLAY_ROOT=application,
                           LEDGERFLOW_VALIDATION_BASELINE_DRIVER=str(task / "tests/baseline_driver.py"))
        with subprocess.Popen(cmd, cwd=working, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary, observer, opening, captured = preserve.watch(process, jobs / group, runner)
    observer["ordinary"] = ordinary
    transport.write(runner / "preservation-observer.json", observer)
    transport.write(runner / "workflow-observer.json", {
        role: {key: value for key, value in row.items() if key != "direct_capture"} for role, row in captured.items()
    })
    native_path = trial / "result.json"
    intake = trial / "verifier/transport-diagnostic.json"
    native, diagnostic = transport.read(native_path), transport.read(intake)
    teardown = previous.audit_engine(trial, native)
    require(native["task_name"] == TASK and native["task_checksum"] == target["task_checksum"]
            and transport.read(trial / "lock.json")["task"]["digest"] == target["task_lock_digest"]
            and native["exception_info"] is None and native["reward_valid"] is True and process.returncode == 0
            and native["verifier_result"]["rewards"] == {"reward": 0} and native["verifier_environment_mode"] == "separate"
            and diagnostic["task_grade_valid"] is False and diagnostic["verifier_interfaces"] == ["lo"],
            "Native replay transport failed its exact lock, trial or separate verifier binding")
    assertions, source_receipts = preserve.assess_sources(trial, native, observer, diagnostic, runner, target)
    evidence = transport.compare_transfers(trial, fixed, opening, captured, diagnostic)
    workflow = target["native_workflow_targets"]
    typed = output / "typed-workflow-coverage.json"
    transport.write(typed, coverage(workflow, native, fixed, opening, captured, evidence))
    if case == "untouched":
        workload = baseline_check.baseline_result(expectations, evidence, captured, workflow, args.world, trial, diagnostic)
        submissions = diagnostic["ordinary_artifact_sha256"]
    else:
        directory, submissions = previous.artifact_digests(trial, diagnostic, "nop" if case == "nop" else "oracle")
        if case != "nop":
            require(submissions["changes.json"] == target["approved_bundle_sha256"], "Native workflow used a different replacement")
        workload = previous.evaluate("replay" if case == "repaired" else case, workflow["independent_frozen_proposals"],
                                     evidence, captured, expectations, args.world / "sources/history", directory)
    if original is not None:
        require(original["native_trial_id"] != native["id"] and original["scope_assertions_sha256"] == canonical_digest(assertions)
                and {row["writer_container_id"] for row in original["source_receipts"].values()}.isdisjoint(
                    row["writer_container_id"] for row in source_receipts.values()), "Replay scope or original writers overlap")
        if case == "repaired":
            require(all(submissions[name] == original["submissions"][name] for name in
                        ("changes.json", "financial_summary.csv", "partition_results.json", "publication_manifest.json")),
                    "Fresh candidate replay changed the accepted financial outputs or submitted source identity")
    receipt = {
        "status": "passed-native-preservation-replay-control", "case": case,
        "task_checksum": target["task_checksum"], "task_lock_digest": target["task_lock_digest"],
        "world_input_digest": target["world_input_digest"], "preregistered_targets_sha256": target_pin,
        "native_trial_id": native["id"], "native_trial_path": trial.relative_to(output).as_posix(),
        "original_trial_id": original["native_trial_id"] if original else None,
        "native_result_sha256": tagged(native_path), "verifier_intake_sha256": tagged(intake),
        "native_manifest_sha256": tagged(trial / "artifacts/manifest.json"), "typed_workflow_sha256": tagged(typed),
        "workflow_observer_sha256": tagged(runner / "workflow-observer.json"),
        "source_observer_sha256": tagged(runner / "preservation-observer.json"),
        "scope_assertions_sha256": canonical_digest(assertions), "source_receipts": source_receipts,
        "preservation_assertions_passed": len(assertions), "workload": workload, "submissions": submissions,
        "accepted_benchmark_vector": None, "observed_image_pulls": 0, "scoped_cleanup": teardown,
    }
    transport.write(output / "receipt.json", receipt)
    print(json.dumps({"case": case, "trial_id": native["id"], "preservation_assertions": len(assertions)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "world", "targets"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--case", choices=AGENTS)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    for name in ("task", "world", "targets", "original", "output"):
        path = getattr(args, name)
        if path is not None:
            setattr(args, name, path.resolve())
    fixed, expected, target, bundle = predeclare(args.task, args.world)
    if args.prepare and args.case is None and args.output is not None:
        prepare(args, fixed, target, bundle)
    elif args.case and args.output and not args.prepare:
        run(args, fixed, expected, target)
    elif not any((args.case, args.output, args.original, args.prepare)):
        with args.targets.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(target, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    else:
        parser.error("Provide a fresh output for either --prepare or a native --case")


if __name__ == "__main__":
    main()
