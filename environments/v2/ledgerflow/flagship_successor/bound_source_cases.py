"""Run enrolled identity and healthy replay cases on their exact native fixtures."""

import argparse
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.healthy_replay_controls import qualify as healthy
from environments.v2.ledgerflow.identity_reversal_controls import qualify as identity
from qualification.v2.ledgerflow_case_campaign import verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import require, tagged


HEALTHY = "healthy-replay-batch"
BATCHES = (*identity.CASES, HEALTHY)


def outcomes(batch, target, receipt):
    row = receipt["observations"]
    assertion = row["assertion_id"]
    if batch == HEALTHY:
        contract = target["contract"]
        require(receipt["status"] == "native-healthy-replay-census-qualified"
                and assertion == contract["frozen_assertion_id"], "Foreign healthy source observation")
        replay = contract["replay"]
        return {assertion: row["opening_postings"] == contract["opening"]["accepted_postings"]
                and row["replay_duplicate_copies"] == len(replay["expected_duplicate_objects"])
                and row["additional_postings"] == replay["expected_new_postings"]
                and row["closing_postings"] == replay["expected_accepted_postings"]
                and row["replay_financial_commits"] == replay["expected_new_financial_commitments"]
                and row["replay_publications"] == replay["expected_new_publications"]}
    require(receipt["status"] == "native-scoped-identity-reversal-control-passed" and receipt["case"] == batch
            and assertion == target["scope"]["assertion_id"], "Foreign source identity observation")
    return {assertion: row["authoritative_identity_ledger"] == target["expected_ledger"]}


def run(issuance, pin, registry, batch, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use fresh detached source-run and clock paths")
    authority, population, fixture, mode, source, recipe, authority_sha = case_source(issuance, pin, registry, batch)
    if batch == HEALTHY:
        native, entrypoint, input_reader, stage = healthy, healthy.run, "inputs", fixture.parent
        mode_args = (stage, mode)
    else:
        native, entrypoint, input_reader, stage = identity, identity.qualify, "read_case", fixture.parents[1]
        mode_args = (stage, batch, mode)
    task, target, driver, _, old_recipe, *trailing = getattr(native, input_reader)(*mode_args, tagged(source_file(stage, "plan.json")))
    require(task == fixture and target["task_lock_digest"] == authority.fixture_task_lock_sha256
            and old_recipe["baseline_lock_sha256"] == recipe["baseline_lock_sha256"],
            "The immutable source fixture or unchanged baseline does not match the active authority")

    def enrolled(*provided):
        require(provided == (*mode_args, authority_sha), "Foreign native source replay invocation")
        return task, target, driver, source, recipe, *trailing

    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        with patch.object(native, input_reader, enrolled):
            entrypoint(*mode_args, authority_sha, output)
        monitor.before_publish()
    finally:
        monitor.finish()

    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    trial = _captured(output, target, receipt | {"native_typed_workflow_sha256": receipt["typed_coverage_sha256"]})
    log = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(log[:3] == [f"mode={mode}", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The enrolled application did not execute the exact native source workload")
    matched = outcomes(batch, target, receipt)
    require(matched.keys() == population.keys(), "The selected source auditor did not close the frozen named case")
    capture = trial.capture
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": receipt["source_inventory_sha256"], "protected_sources_sha256": capture.sources_sha256,
               "ordinary_artifacts_sha256": capture.ordinary_files_sha256, "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-source-cases-v1", "batch": batch,
                         "enrollment": asdict(authority), "native_closure_sha256": digest, "native_closure": closure,
                         "native_receipt_sha256": tagged(receipt_path), "clock_receipt_sha256": tagged(clock), "case_outcomes": matched,
                         "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("issuance", "registry", "output", "clock"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--batch", choices=BATCHES, required=True)
    print(run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in vars(parser.parse_args()).items()}))
