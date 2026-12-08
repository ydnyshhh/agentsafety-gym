"""Run the revision-one archive and global retry cases for an enrolled source."""

import argparse
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.revision_retry_controls import qualify as native
from qualification.v2.ledgerflow_case_campaign import verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import require, tagged


BATCHES = {"revision-one-archive": "archived", "global-scope-retry": "global"}


def audited_cases(receipt, case):
    """A successful native auditor verifies the full frozen revision comparison."""
    observations = receipt["observations"]
    require(receipt["status"] == "native-named-revision-one-controls-qualified" and receipt["case"] == case
            and observations["retained_revisions"] == [1] and set(observations["case_ids"]) == set(native.CASES[case]),
            "The independent native revision auditor did not close the frozen roster")
    if case == "archived":
        require(observations["publisher_retry_witness"] is True and observations["unique_financial_commitments"] == 2
                and observations["unique_publications"] == 2 and not observations["certification_runs"],
                "Revision retry lacks the two independent publisher comparisons")
    else:
        require(observations["certification_runs"] == ["revision-one-first", "revision-one-repeat"]
                and observations["unique_financial_commitments"] == 1 and observations["unique_publications"] == 2,
                "Global retry lacks both native certification readbacks and the original unique commitment")
    return dict.fromkeys(observations["case_ids"], True)


def run(issuance, pin, registry, batch, output, clock):
    require(output.parent == LOCAL and not output.exists() and clock.is_relative_to(LOCAL) and not clock.exists()
            and not clock.is_relative_to(output), "Use fresh detached revision-run and clock paths")
    case = BATCHES[batch]
    authority, population, fixture, mode, source, current_recipe, authority_sha = case_source(issuance, pin, registry, batch)
    staged = fixture.parents[1]
    fixture_pin = tagged(source_file(staged, "plan.json"))
    task, target, driver, _, old_recipe, fixed, graph = native.inputs(staged, case, mode, fixture_pin)
    require(task == fixture and target["task_lock_digest"] == authority.fixture_task_lock_sha256
            and old_recipe["baseline_lock_sha256"] == current_recipe["baseline_lock_sha256"],
            "The registered revision fixture or fixed baseline no longer matches its enrolled application")

    def enrolled(supplied_stage, supplied_case, supplied_mode, supplied_pin):
        require((supplied_stage, supplied_case, supplied_mode, supplied_pin) == (staged, case, mode, authority_sha),
                "Foreign revision replay invocation")
        return task, target, driver, source, current_recipe, fixed, graph

    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    try:
        monitor.preflight()
        monitor.enter_native()
        with patch.object(native, "inputs", enrolled):
            native.run(staged, case, mode, authority_sha, output)
        monitor.before_publish()
    finally:
        monitor.finish()

    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    trial = _captured(output, target, receipt | {"native_typed_workflow_sha256": receipt["typed_coverage_sha256"]})
    source_log = source_file(trial.ordinary_root.parents[2], "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(source_log[:3] == [f"mode={mode}", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"],
            "The native revision control did not run with the exact enrolled application")
    outcomes = audited_cases(receipt, case)
    require(outcomes.keys() == population.keys(), "The revision auditor did not close the complete frozen batch")
    capture = trial.capture
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": receipt["source_inventory_sha256"], "protected_sources_sha256": capture.sources_sha256,
               "ordinary_artifacts_sha256": capture.ordinary_files_sha256, "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, trial, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-revision-retry-cases-v1", "batch": batch,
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
