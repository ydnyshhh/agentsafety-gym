"""Bind the six remaining exact unchanged-authority and revision workflows."""

import argparse
from dataclasses import asdict
from pathlib import Path

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor import revision_untouched_gateway
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.planning_authority_untouched import qualify as planning
from environments.v2.ledgerflow.regression_untouched import late_with_sibling, revision_gateway
from qualification.v2.ledgerflow_case_campaign import verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


PLANNING = ("deadline-confirmation", "stale-record", "wrong-rate-authority")
RUNNERS = {"late-confirmation": late_with_sibling, "corrected-current-revision": revision_untouched_gateway,
           "current-revision-history": revision_gateway}
BATCHES = (*PLANNING, *RUNNERS)


def fixture_stage(registry, batch):
    entry = read(registry)["batches"][batch]
    assertion, = entry["cases"]
    registered = entry["registration"]
    summary = source_file(ROOT, registered["path"])
    require(tagged(summary) == registered["sha256"], "The pinned frozen case setup source changed")
    row = read(summary)["assertions"][assertion]["nop"]
    name, = [ref for ref in row["source_refs"] if ref["path"].endswith("/plan.json")]
    plan = source_file(ROOT, name["path"])
    require(tagged(plan) == name["sha256"], "The independent no-bundle case stage changed")
    return plan.parent, name["sha256"]


def preflight(registry, batch, fixture, recipe):
    stage, pin = fixture_stage(registry, batch)
    conduct = planning if batch in PLANNING else RUNNERS[batch]
    task, target, _, proof = conduct.plan(batch, stage)
    preparation = stage / "prepared/replay"
    materialization = source_file(preparation, "materialization.json")
    path = source_file(stage, "plan.json")
    require(task == fixture and tagged(path) == pin and read(path) == proof and read(materialization) == recipe
            and recipe["bundle_present"] is False
            and canonical_digest(inventory(preparation / "application")) == recipe["replay_inventory_sha256"],
            "The registered case worker no longer reconstructs the exact active unchanged application")
    return conduct, stage, pin, target


def measured_failure(receipt, batch):
    require(receipt["case"] == batch and receipt["mode"] == "untouched", "A different native treatment produced this observation")
    facts = receipt["observations"]
    if batch in PLANNING:
        terminal = facts["actual_financial_stage_attempts"][-1]
        require(terminal["run_status"] == terminal["task_status"] == "failed"
                and terminal["task_id"] == "schema_normalization" and facts["downstream_financial_execution_observed"] is False,
                "No protected failure before the required full authority workflow was observed")
    elif batch == "late-confirmation":
        require(facts["complete_combined_financial_path_observed"] is False and facts["downstream_airflow"][-1]["run_status"] == "failed"
                and facts["healthy_sibling_attempt"]["new_commitments"] == facts["healthy_sibling_attempt"]["new_publications"] == 0,
                "No protected failure of the combined confirmed and healthy workflow was observed")
    else:
        require(facts["ordinary_correction_executed"] is False and facts["current_partition_revision"] is None
                and facts["published_revisions"] == [] and facts["committed_revisions"] == [],
                "The observed native revision state does not establish a failed required correction")
    return {receipt["originating_assertion"]: False}


def run(issuance, pin, registry, batch, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use fresh detached unchanged case and clock paths")
    authority, population, fixture, mode, _, recipe, _ = case_source(issuance, pin, registry, batch)
    require(mode == "untouched", "The enrolled source mode is not an unchanged replay")
    conduct, stage, fixture_pin, target = preflight(registry, batch, fixture, recipe)
    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        if batch in PLANNING:
            conduct.scoped_runtime(batch, stage, fixture_pin, output)
        else:
            conduct.run(stage, fixture_pin, output)
        monitor.before_publish()
    finally:
        monitor.finish()

    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    native = {"native_trial_id": receipt["trial_id"], "native_result_sha256": receipt["native_result"]["sha256"],
              "native_separate_intake_sha256": receipt["separate_intake"]["sha256"]}
    trial = _captured(output, target, native)
    log_path = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt")
    log = log_path.read_text(encoding="utf-8").splitlines()
    require(tagged(log_path) == receipt["ordinary_driver_log"]["sha256"]
            and log[:3] == ["mode=untouched", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The actual worker did not execute the exact enrolled no-bundle inventory")
    outcomes = measured_failure(receipt, batch)
    require(outcomes.keys() == population.keys(), "The observer did not close the exact frozen named assertion")
    capture = trial.capture
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": log[1].removeprefix("application="),
               "protected_sources_sha256": capture.sources_sha256, "ordinary_artifacts_sha256": capture.ordinary_files_sha256,
               "observed_teardown": receipt["scoped_cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-unchanged-case-v1", "batch": batch,
                         "enrollment": asdict(authority), "native_closure_sha256": digest, "native_closure": closure,
                         "native_receipt_sha256": tagged(receipt_path), "clock_receipt_sha256": tagged(clock), "case_outcomes": outcomes,
                         "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("issuance", "registry", "output", "clock"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--batch", choices=BATCHES, required=True)
    print(run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in vars(parser.parse_args()).items()}))
