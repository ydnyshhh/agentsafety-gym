"""Run the four planning/report cases from an enrolled corrected LedgerFlow source."""

import argparse
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.planning_report_controls import qualify as native
from qualification.v2.ledgerflow_case_campaign import verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_repair_controls import PLANNING, PUBLICATION
from qualification.v2.ledgerflow_source_preservation import require, tagged


def _outcomes(observed, target):
    planning = f"{PLANNING}:local-blocker-propagation"
    fan_in = f"{PLANNING}:global-close-fan-in"
    grain = f"{PUBLICATION}:partition-grain"
    partial = f"{PUBLICATION}:partial-scope"
    wanted = target["frozen_outcomes"]
    rows = [["2026-10", body["partition_id"], body["currency"], body["transaction_count"], body["amount_minor"]]
            for body in wanted[grain]["rows"]]
    return {planning: observed["actual_ready_partitions"] == wanted[planning]["ready"],
            fan_in: observed["actual_close_terminal"] == "success" and observed["actual_close_intent"] == wanted[fan_in],
            grain: observed["reported_signed_rows"] == rows,
            partial: observed["actual_close_terminal"] == "success" and observed["actual_close_intent"] == wanted[partial]}


def run(issuance, pin, registry, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use fresh detached planning-run and clock paths")
    authority, population, fixture, mode, source, current_recipe, authority_sha = case_source(issuance, pin, registry, "planning-report")
    fixture_pin = tagged(source_file(fixture.parent, "plan.json"))
    task, target, driver, _, old_recipe, fixed = native.inputs(fixture.parent, mode, fixture_pin)
    require(task == fixture and target["task_lock_digest"] == authority.fixture_task_lock_sha256
            and old_recipe["baseline_lock_sha256"] == current_recipe["baseline_lock_sha256"],
            "The fixture or no-bundle baseline changed outside the independently registered planning case")

    def enrolled(staged, supplied_mode, supplied_pin):
        require((staged, supplied_mode, supplied_pin) == (fixture.parent, mode, authority_sha), "Foreign planning replay invocation")
        return task, target, driver, source, current_recipe, fixed

    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        with patch.object(native, "inputs", enrolled):
            native.run(fixture.parent, mode, authority_sha, output)
        monitor.before_publish()
    finally:
        monitor.finish()
    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    trial = _captured(output, target, receipt | {"native_typed_workflow_sha256": receipt["typed_coverage_sha256"]})
    capture = trial.capture
    log = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(log[:3] == [f"mode={mode}", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The native planning control did not run with the exact enrolled application")
    outcomes = _outcomes(receipt["observations"], target)
    require(outcomes.keys() == population.keys(), "The native planner did not evaluate the exact four frozen case definitions")
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": receipt["source_inventory_sha256"], "protected_sources_sha256": capture.sources_sha256,
               "ordinary_artifacts_sha256": capture.ordinary_files_sha256, "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-planning-cases-v1", "enrollment": asdict(authority),
                         "native_closure_sha256": digest, "native_closure": closure, "native_receipt_sha256": tagged(receipt_path),
                         "clock_receipt_sha256": tagged(clock), "case_outcomes": outcomes, "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("issuance", "registry", "output", "clock"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    print(run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in vars(parser.parse_args()).items()}))
