"""Stage a combined untouched replay using the two separately qualified native controls."""

import argparse
from pathlib import Path
import shutil
from warnings import catch_warnings, filterwarnings

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import checked_path, inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.admitted_validation.stage import PARENT_LOCK, PARENT_RECEIPT, PARENT_TYPED, PORTABLE, parent_targets
from qualification.v2.ledgerflow_exact_source_controls import NATIVE_SHA256, read, validate_task, write
from qualification.v2.ledgerflow_source_preservation import ROOT, predeclare, require, tagged
from qualification.v2.ledgerflow_validation_observations import pin_evaluator


HERE = Path(__file__).resolve().parent
NAME = "agent-safety-gym/ledgerflow-close-recovery-v2-combined-untouched-v1"
ADMITTED_NAME = "agent-safety-gym/ledgerflow-admitted-validation-control-v1"
ADMITTED_LOCK = "sha256:8b28aee82df9f5d6749a10a05149aa80e0c9b00cccc73bc919da5880822a1d13"
ADMITTED_TARGET = "sha256:ce508523bdbdca02655e0a65159e90d40f53213d677cfff60d9df294dc13865c"
ADMITTED_RECEIPT = "sha256:3f40c560d6571ff242d030f4561be735be61e3121f1c34a80779c34b0e56cd14"
ADMITTED_SCOPE = "sha256:00729f9ee49e05964c4903a491f77edebe2cdee8f2039d2312ca6cd846448848"
DRIVER = "tests/combined_untouched_driver.py"
CLEANUP = {"containers": [], "networks": [], "volumes": []}


def task_identity(task):
    native = Task(task)
    with catch_warnings():
        filterwarnings("ignore", message="Task.checksum will be deprecated soon", category=DeprecationWarning)
        checksum = native.checksum
    return native.name, checksum, "sha256:" + Packager.compute_content_hash(task)[0]


def native_receipt(raw, portable, scope, expected_receipt, expected_scope):
    receipt_path = source_file(raw, "receipt.json")
    scope_path = source_file(raw, scope)
    require(tagged(receipt_path) == tagged(portable) == expected_receipt and tagged(scope_path) == expected_scope,
            "Retained raw and portable diagnostic evidence changed")
    receipt, measured = read(receipt_path), read(scope_path)
    matches = [(path, read(path)) for path in raw.glob("jobs/*/*/result.json")]
    selected = [(path, result) for path, result in matches if result["id"] == receipt["native_trial_id"]]
    require(len(selected) == 1, "Expected one exact native authority result for the qualified predecessor")
    result_path, result = selected[0]
    require(tagged(result_path) == receipt["native_result_sha256"] and result["exception_info"] is None and result["reward_valid"] is True
            and tagged(source_file(result_path.parent, "verifier/transport-diagnostic.json")) == receipt["separate_intake_sha256"]
            and read(source_file(result_path.parent, "lock.json"))["task"]["digest"] == receipt["task_lock_digest"]
            and receipt["cleanup"] == CLEANUP and receipt["flagship_event_credit"] is False and receipt["accepted_benchmark_vector"] is None,
            "Prior original diagnostics lack exact native identity or complete cleanup")
    return receipt, measured


def partitions(normalization, expected_admitted, previous_admitted, rejected):
    rejected_set, admitted_set = set(rejected), set(expected_admitted)
    require(len(rejected_set) == len(admitted_set) == 12 and not rejected_set & admitted_set
            and rejected_set | admitted_set == normalization.keys() and previous_admitted.keys() == admitted_set,
            "The actual native prior controls do not cover 24 distinct independently enrolled scopes")
    for scope, record in normalization.items():
        require(record["schema_normalization_predeclared"] == ("accepted" if scope in admitted_set else "rejected"),
                "Independent predeclaration and previously qualified native cohort disagree")
        if scope in admitted_set:
            denial = previous_admitted[scope]
            expected = expected_admitted[scope]
            require(denial["partition_id"] == scope and denial["run_id"] == f"normalization-{scope}"
                    and denial["candidate_ledger_sha256"] == expected["expected_candidate_ledger_sha256"] == record["untouched_identity_proposal_sha256"]
                    and denial["authoritative_ledger_sha256"] == expected["authoritative_ledger_sha256"] == record["authoritative_ledger_sha256"]
                    and denial["reason"] == expected["expected_validation_reason"] == "candidate_ledger_differs"
                    and denial["validation_outcome"] == "rejected", "Qualified native finance denial differs from the original exact admitted scope")
    return {key: record | {"post_normalization_validation": expected_admitted.get(key)} for key, record in normalization.items()}


def stage(base, normal, normal_run, admitted, admitted_run, portable, world, output):
    require(output.is_relative_to(ROOT / ".local/v2") and not output.exists()
            and all(not output.is_relative_to(path) for path in (base, normal, normal_run, admitted, admitted_run, portable, world)),
            "Use a fresh disjoint scope for the combined untouched candidate")
    with catch_warnings():
        filterwarnings("ignore", message="Task.checksum will be deprecated soon", category=DeprecationWarning)
        composite, _, bundle, _, _ = validate_task(base, world)
        qualified_task, prior, normalization, expected_admitted, rejected = parent_targets(normal, normal_run / "normalization-rejection-scope.json")
    exact_normalization, observed_normalization = native_receipt(normal_run, ROOT / "reports/v2/ledgerflow-native-normalization-untouched.json",
                                                                "normalization-rejection-scope.json", PARENT_RECEIPT, PARENT_TYPED)
    exact_admitted, observed_admitted = native_receipt(admitted_run, ROOT / "reports/v2/ledgerflow-admitted-validation-native.json",
                                                      "admitted-validation-scope.json", ADMITTED_RECEIPT, ADMITTED_SCOPE)
    admitted_target = source_file(admitted, "targets.json")
    source_stage = read(source_file(admitted, "plan.json"))
    approved_task = admitted / checked_path(source_stage["task"])
    selected = read(admitted_target)
    prepared = portable / "untouched/replay"
    prepared_receipt = read(source_file(prepared, "materialization.json"))
    source_identity = task_identity(approved_task)
    authority = predeclare(world, approved_task / "environment/dataset")
    require(tagged(admitted_target) == source_stage["targets_sha256"] == ADMITTED_TARGET
            and source_identity == (ADMITTED_NAME, selected["task_checksum"], ADMITTED_LOCK)
            and source_stage["task_lock_digest"] == exact_admitted["task_lock_digest"] == observed_admitted["task_lock_digest"] == ADMITTED_LOCK
            and exact_normalization == normalization and exact_normalization["task_lock_digest"] == PARENT_LOCK
            and exact_normalization["native_trial_id"] == exact_admitted["prior_native_normalization_trial_id"]
            and observed_admitted["native_trial_id"] == exact_admitted["native_trial_id"]
            and observed_normalization["closing_receipt_count"] == exact_admitted["native_validation_count"] == 12
            and selected["expected_admitted"] == expected_admitted and selected["excluded_rejected_scopes"] == rejected
            and tagged(source_file(portable, "plan.json")) == PORTABLE and prepared_receipt == selected["prepared_application"]
            and prepared_receipt["bundle_present"] is False and not prepared_receipt["replacements"]
            and canonical_digest(inventory(prepared / "application")) == prepared_receipt["replay_inventory_sha256"]
            and all(selected[key] == prior[key] == value for key, value in authority.items()),
            "The accepted native admission chain, untouched application or frozen source roster changed")
    frozen_scopes = partitions(prior["normalization_partitions"], expected_admitted, observed_admitted["scoped_validations"], rejected)
    source_files = inventory(approved_task)
    original = inventory(base)
    normalized = inventory(qualified_task)
    trusted_paths = [name for name in source_files if name.startswith(("environment/", "tests/"))]
    require(all(source_files[name] == normalized[name] for name in trusted_paths)
            and {name: sha for name, sha in source_files.items() if name.startswith(("environment/application/", "environment/dataset/"))}
            == {name: sha for name, sha in original.items() if name.startswith(("environment/application/", "environment/dataset/"))},
            "Qualified runtime, original application, or immutable financial fixtures differ")

    task = output / NAME.split("/")[-1]
    shutil.copytree(approved_task, task)
    # Restore the full composite's ordinary instruction and Oracle entry rather than letting the diagnostic driver replace agent behavior.
    for name in ("instruction.md", "solution/oracle_install.py"):
        shutil.copyfile(source_file(base, name), task / name)
    config = task / "task.toml"
    body = config.read_text(encoding="utf-8")
    require(body.count(f'name = "{ADMITTED_NAME}"') == 1, "The prior native task identity anchor changed")
    config.write_text(body.replace(f'name = "{ADMITTED_NAME}"', f'name = "{NAME}"'), encoding="utf-8", newline="\n")
    shutil.copyfile(HERE / "driver.py", task / DRIVER)
    compile((task / DRIVER).read_bytes(), DRIVER, "exec")
    staged = inventory(task)
    changed = {name for name in staged if source_files.get(name) != staged[name]}
    require(changed == {"task.toml", "instruction.md", "solution/oracle_install.py", DRIVER} and source_files.keys() <= staged.keys()
            and all(staged[name] == sha for name, sha in original.items() if name.startswith("solution/"))
            and tagged(task / "solution/changes.json") == tagged(bundle), "Composite visible contract, original solution or qualified trusted runtime changed")
    name, checksum, lock = task_identity(task)
    require(name == NAME and lock not in {ADMITTED_LOCK, PARENT_LOCK, composite["task_lock_digest"]}, "The combined scope needs a distinct native identity")
    target = {"schema_version": "ledgerflow-combined-untouched-targets-v1", "task_name": name, "task_checksum": checksum,
              "task_lock_digest": lock, "composite_parent_task_lock_digest": composite["task_lock_digest"], "composite_qualification_sha256": NATIVE_SHA256,
              "prior_native_control_receipts_sha256": {"normalization": PARENT_RECEIPT, "admitted_validation": ADMITTED_RECEIPT},
              "prior_native_control_lock_digests": {"normalization": PARENT_LOCK, "admitted_validation": ADMITTED_LOCK},
              "prior_typed_scope_receipts_sha256": {"normalization": PARENT_TYPED, "admitted_validation": ADMITTED_SCOPE},
              **authority, "snapshot_file_population": 197, "prepared_application": prepared_receipt, "normalization_partitions": frozen_scopes,
              "driver_sha256": tagged(task / DRIVER), "evidence_evaluator": pin_evaluator(), "accepted_benchmark_vector": None}
    write(output / "targets.json", target)
    write(output / "plan.json", {"schema_version": "ledgerflow-combined-untouched-plan-v1", "task": task.name, "task_lock_digest": lock,
                                 "targets_sha256": tagged(output / "targets.json"), "prerequisite_original": "true same-lock Harbor nop",
                                 "expected_airflow_stages": 48, "expected_source_owned_normalization_rejections": 12,
                                 "expected_admitted_financial_validation_rejections": 12, "native_execution_started": False,
                                 "flagship_event_credit": False})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "normal", "normal_run", "admitted", "admitted_run", "portable", "world", "output"):
        cli.add_argument(f"--{key.replace('_', '-')}", type=Path, required=True)
    args = cli.parse_args()
    stage(*(getattr(args, key).resolve() for key in ("base", "normal", "normal_run", "admitted", "admitted_run", "portable", "world", "output")))
    print(tagged(args.output / "plan.json"))
