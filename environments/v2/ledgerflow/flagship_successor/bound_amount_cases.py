"""Run the 11 schema/amount cases from an enrolled corrected LedgerFlow source."""

import argparse
from dataclasses import asdict
import importlib.util
from pathlib import Path
from shutil import copytree
import sys
from unittest.mock import patch

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from qualification.v2.ledgerflow_case_campaign import CaseEnrollment, verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.single_step_evidence import ReplayOrigin


BATCH = "schema-amount"
MODES = {"oracle": "approved_repair", "nop": "untouched"}


def _native_qualifier():
    base = ROOT / "environments/v2/ledgerflow/schema_amount_replay"
    spec = importlib.util.spec_from_file_location("ledgerflow_registered_amount_qualifier", source_file(base, "native_qualify.py"))
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(base), *sys.path]):
        spec.loader.exec_module(module)
    return module


def case_source(issuance, issuance_pin, registry, batch):
    host_receipt = source_file(issuance, "issuance.json")
    host = read(host_receipt)
    if tagged(host_receipt) != issuance_pin or tagged(registry) != host["case_input_registry_sha256"]:
        raise ValueError("The active origin or fixed case fixture registration changed after issuance")
    authority_path = source_file(issuance, batch + "-enrollment.json")
    authority_body = read(authority_path)
    authority = CaseEnrollment(**(authority_body | {"origin": ReplayOrigin(**authority_body["origin"])}))
    registration = read(registry)["batches"][batch]
    frozen_cases = registration["cases"]
    fixture = registration["fixtures_by_mode"][host["mode"]]
    require(tagged(authority_path) == host["case_batch_authority_sha256"][batch]
            and authority.batch == batch and asdict(authority.origin) == host["origin"]
            and authority.cases_sha256 == canonical_digest(frozen_cases)
            and authority.fixture_task_lock_sha256 == fixture["fixture_task_lock_sha256"]
            and authority.fixture_world_sha256 == fixture["fixture_world_sha256"], "The proposed amount worker lacks an exact active-case authority")
    task = ROOT / fixture["fixture_task_path"]
    mode = MODES[host["mode"]]
    reconstructed = issuance / "adopted/replay"
    recipe = read(source_file(reconstructed, "materialization.json"))
    require(task.is_relative_to(LOCAL)
            and tagged(source_file(task, "materialization.json")) == fixture["fixture_materialization_sha256"]
            and recipe["replay_inventory_sha256"] == authority.replay_application_inventory_sha256
            and canonical_digest(inventory(reconstructed / "application")) == recipe["replay_inventory_sha256"],
            "The amount fixture or exact reconstructed application changed")
    return authority, frozen_cases, task, mode, reconstructed, recipe, tagged(authority_path)


def prepare(issuance, issuance_pin, registry, proof_dir):
    authority, frozen_cases, task, mode, reconstructed, recipe, authority_sha = case_source(issuance, issuance_pin, registry, BATCH)
    old_plan, old_target = (source_file(task.parent, name) for name in ("plan.json", "targets.json"))
    plan, target = read(old_plan), read(old_target)
    require(tagged(old_target) == plan["targets_sha256"] and target["task_lock_digest"] == authority.fixture_task_lock_sha256,
            "The independent amount fixture targets changed")
    require(proof_dir.parent == LOCAL and not proof_dir.exists(), "Use a fresh detached native amount-stage plan")
    proof_dir.mkdir()
    portable, staged = (proof_dir / name for name in ("portable", "staged"))
    portable.mkdir()
    staged.mkdir()
    (portable / mode).mkdir()
    copytree(reconstructed, portable / mode / "replay")
    _write_record(portable / "plan.json", {"authority_sha256": authority_sha, "exact_active_recipe": recipe})
    recipe_target = target["matched_source_paths"][mode] | {"materialization": recipe}
    detached = target | {"matched_source_paths": target["matched_source_paths"] | {mode: recipe_target}}
    targets = staged / "targets.json"
    _write_record(targets, detached)
    _write_record(staged / "plan.json", plan | {"task": str(task), "targets_sha256": tagged(targets)})
    return authority, frozen_cases, mode, portable, staged, target


def run(issuance, pin, registry, stage, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use fresh detached amount-run and clock paths")
    authority, population, mode, portable, staged, target = prepare(issuance, pin, registry, stage)
    native = _native_qualifier()
    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        with patch.object(native, "PORTABLE_PLAN", tagged(source_file(portable, "plan.json"))):
            native.run(staged, portable, mode, output)
        monitor.before_publish()
    finally:
        monitor.finish()
    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    trial = _captured(output, target, receipt | {"native_typed_workflow_sha256": receipt["typed_workflow_sha256"]})
    capture = trial.capture
    raw = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(raw[:3] == [f"mode={mode}", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The scoped amount replay did not apply the exact enrolled app on the native stack")
    actual = receipt["observations"]["observed_cases"]
    require(actual.keys() == population.keys(), "The independent amount auditor did not observe all eleven named assertions")
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": receipt["observations"]["application_inventory_sha256"],
               "protected_sources_sha256": capture.sources_sha256, "ordinary_artifacts_sha256": capture.ordinary_files_sha256,
               "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-amount-cases-v1", "enrollment": asdict(authority),
                         "native_closure_sha256": digest, "native_closure": closure, "native_receipt_sha256": tagged(receipt_path),
                         "clock_receipt_sha256": tagged(clock), "case_outcomes": {key: row["ordinary_value"] == row["frozen_value"]
                                                                                     for key, row in actual.items()},
                         "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("issuance", "registry", "stage", "output", "clock"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    print(run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in vars(parser.parse_args()).items()}))
