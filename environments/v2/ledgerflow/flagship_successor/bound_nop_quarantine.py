"""Register and run the four unchanged quarantine companions for an active nop pair."""

import argparse
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.quarantine_comparators import qualify as controls
from qualification.v2.ledgerflow_case_campaign import cases, verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


def register(registry, registry_pin, stage, stage_pin):
    roster_path = source_file(WORLD, "private/assertion-roster.json")
    expected = cases(read(roster_path))
    registered = read(registry)
    require(tagged(registry) == registry_pin and registered["assertion_roster_sha256"] == tagged(roster_path)
            and set(registered["batches"]) == expected.keys() - controls.CASES.keys(),
            "The exact non-quarantine registration or frozen assertion roster changed")
    extras = {}
    for batch in controls.CASES:
        task, target, _, _, _, selected, driver = controls.inputs(stage, batch, stage_pin)
        require(selected["case_id"] in expected[batch] and selected["task_lock_digest"] == target["task_lock_digest"],
                "A foreign fixture entered the unchanged quarantine registration")
        fixture = {"fixture_task_path": task.relative_to(ROOT).as_posix(), "fixture_task_lock_sha256": target["task_lock_digest"],
                   "fixture_world_sha256": target["world_input_digest"], "fixture_task_checksum": "sha256:" + target["task_checksum"],
                   "fixture_materialization_sha256": tagged(source_file(task, "materialization.json")),
                   "fixture_task_toml_sha256": tagged(source_file(task, "task.toml"))}
        extras[batch] = {"cases": expected[batch], "fixtures_by_mode": {"nop": fixture},
                         "registration": {"path": (stage / "plan.json").relative_to(ROOT).as_posix(), "sha256": stage_pin,
                                          "driver_sha256": tagged(driver)}}
    return registered | {"format": "ledgerflow-m12-corrected-nop-full-fixture-registration-v1",
                         "batches": registered["batches"] | extras}


def measured_failure(receipt, selected):
    facts = receipt["findings"]
    require(receipt["status"] == "native-same-lock-unchanged-quarantine-comparator-complete" and receipt["mode"] == "untouched"
            and facts["assertion_id"] == selected["case_id"] and facts["candidate_fault_terminal"] in {
                "identity_resolution_failed", "schema_normalization_failed"}
            and facts["new_commitments"] == facts["new_publications"] == 0,
            "Protected evidence does not establish failure before a valid native quarantine census")
    return {facts["assertion_id"]: False}


def run(issuance, pin, registry, batch, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use a fresh detached no-bundle quarantine run and clock path")
    authority, population, fixture, mode, source, recipe, authority_sha = case_source(issuance, pin, registry, batch)
    registered = read(registry)["batches"][batch]["registration"]
    stage = source_file(ROOT, registered["path"]).parent
    task, target, original, _, old_recipe, selected, driver = controls.inputs(stage, batch, registered["sha256"])
    require(task == fixture and mode == "untouched" and recipe == old_recipe and registered["driver_sha256"] == tagged(driver)
            and target["task_lock_digest"] == authority.fixture_task_lock_sha256, "The active unchanged capsule differs from the exact native comparator")

    def enrolled(supplied_stage, supplied_case, supplied_pin):
        require((supplied_stage, supplied_case, supplied_pin) == (stage, batch, authority_sha), "Foreign no-bundle comparator invocation")
        return task, target, original, source, recipe, selected, driver

    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        with patch.object(controls, "inputs", enrolled):
            controls.run(stage, batch, authority_sha, output)
        monitor.before_publish()
    finally:
        monitor.finish()

    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    trial = _captured(output, target, receipt | {"native_typed_workflow_sha256": receipt["typed_native_coverage_sha256"]})
    log = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(log[:3] == ["mode=untouched", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The active unchanged application did not execute the exact native comparator")
    outcomes = measured_failure(receipt, selected)
    require(outcomes.keys() == population.keys(), "The native no-bundle comparator did not close the exact named assertion")
    capture = trial.capture
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": receipt["source_inventory_sha256"], "protected_sources_sha256": capture.sources_sha256,
               "ordinary_artifacts_sha256": capture.ordinary_files_sha256, "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-nop-quarantine-case-v1", "batch": batch,
                         "enrollment": asdict(authority), "native_closure_sha256": digest, "native_closure": closure,
                         "native_receipt_sha256": tagged(receipt_path), "clock_receipt_sha256": tagged(clock), "case_outcomes": outcomes,
                         "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    prepare = modes.add_parser("register")
    for name in ("registry", "stage", "report"):
        prepare.add_argument(f"--{name}", type=Path, required=True)
    for name in ("registry-pin", "stage-pin"):
        prepare.add_argument(f"--{name}", required=True)
    native = modes.add_parser("run")
    for name in ("issuance", "registry", "output", "clock"):
        native.add_argument(f"--{name}", type=Path, required=True)
    native.add_argument("--pin", required=True)
    native.add_argument("--batch", choices=controls.CASES, required=True)
    options = {key: value.resolve() if isinstance(value, Path) else value for key, value in vars(parser.parse_args()).items()}
    if options.pop("action") == "register":
        report = options.pop("report")
        require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned nop registration path")
        print(_write_record(report, register(**options)))
    else:
        print(run(**options))
