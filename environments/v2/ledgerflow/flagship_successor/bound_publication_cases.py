"""Qualify both approved publication corrections from the active adopted source."""

import argparse
import asyncio
from dataclasses import asdict
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from harbor.models.trial.config import AgentConfig

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP
from environments.v2.ledgerflow.flagship_successor import revision_variant
from environments.v2.ledgerflow.flagship_successor.bound_amount_cases import case_source
from environments.v2.ledgerflow.flagship_successor.bound_quarantine import _captured
from environments.v2.ledgerflow.identity_reversal_controls.qualify import AGENT
from environments.v2.ledgerflow.publication_successor import native_qualification as successor
from qualification.v2 import ledgerflow_prior_material_control as lineage
from qualification.v2.ledgerflow_case_campaign import verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import require, tagged


BATCHES = (revision_variant.CASE, successor.CASE)
WORKER_MODULE = "environments.v2.ledgerflow.flagship_successor.bound_publication_cases"
CONFIG_EXPRESSION = 'json.loads(Path("/solution/correction-request.json").read_bytes())'


def preflight(fixture, batch, population, bundle):
    plan_path = source_file(fixture.parent, "plan.json")
    if batch == revision_variant.CASE:
        task, targets, plan = revision_variant.context(fixture.parent, tagged(plan_path))
    else:
        task, targets, plan = successor.read_context(fixture.parent)
    target = read(targets)
    assertion, = population
    request = source_file(fixture, "solution/correction-request.json")
    driver = source_file(fixture, "solution/correction_driver.py").read_text(encoding="utf-8")
    require(task == fixture and assertion == plan["originating_assertion"] == target["mapping"]["originating_assertion"]
            and population[assertion]["input_sha256"] == target["mapping"]["frozen_case_sha256"],
            "The selected publication correction lost its frozen independent case input")
    placements = {CONFIG_EXPRESSION: f"json.loads({request.read_text(encoding='utf-8')!r})",
                  "def main(source, changes):": "def main(source, active_bundle):",
                  "changes.read_bytes()": "active_bundle"}
    for old, new in placements.items():
        require(driver.count(old) == 1, "The native correction driver lost its exact authorized input anchor")
        driver = driver.replace(old, new)
    driver += f'''

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--mode", choices=("approved_repair",), required=True)
    main(parser.parse_args().source, bytes.fromhex({bundle.hex()!r}))
'''
    compile(driver, str(plan_path), "exec")
    return task, targets, plan, target, driver


def published(output, fixture, target, authority):
    receipt_path = source_file(output, "receipt.json")
    receipt = read(receipt_path)
    evidence = _captured(output, target, receipt | {"native_separate_intake_sha256": receipt["isolated_intake_sha256"]})
    trial, runner = evidence.ordinary_root.parents[2], output / "runner"
    log = source_file(trial, "agent/native-amount-driver.txt").read_text(encoding="utf-8").splitlines()
    require(log[:3] == ["mode=approved_repair", f"application={authority.replay_application_inventory_sha256}", "exit_code=0"]
            and evidence.ordinary_files["changes.json"] == authority.origin.replay_input_sha256
            and evidence.ordinary_files.keys() == {"changes.json", "correction-control.json"} and receipt["cleanup"] == CLEANUP,
            "The protected native correction must authenticate the evaluated application and exact source archive")
    reader, helpers = successor.load_helpers()
    native = read(source_file(trial, "result.json"))
    require(receipt["status"] == "native-publication-successor-control-passed" and native["agent_info"]["name"] == "ledgerflow-native-amount-control"
            and receipt["originating_assertion"] == target["mapping"]["originating_assertion"], "Native publication correction used a foreign fixture or driver")
    intake = read(source_file(trial, "verifier/transport-diagnostic.json"))
    observer = read(source_file(runner, "source-observer.json"))
    actors = read(source_file(runner, "workflow-observer.json"))
    openings = {role: read(source_file(runner, f"opening-{role}.json")) for role in actors}
    sources = {role: read(source_file(runner, f"sealed-{role}.json")) for role in actors}
    captured = {role: row | {"direct_capture": sources[role]} for role, row in actors.items()}
    fixed = read(source_file(fixture, "materialization.json"))
    finite = target | {"snapshot_file_population": sum(map(len, target["expected_files"].values()))}
    require(helpers.preserve_fixture(trial, native, observer, intake, runner, finite) == receipt["source_preservation"],
            "The independent former-publication source custody did not agree")
    verified = helpers.transport.compare_transfers(trial, fixed, openings, captured, intake)
    ordinary = read(source_file(evidence.ordinary_root, "correction-control.json"))
    require(reader.audit(target, verified, captured, ordinary) == receipt["native_observation"],
            "The protected audit did not independently reproduce the native correction")
    graph = read(source_file(fixture, "environment/dataset/rules/dependency-registry.json"))
    with patch.object(lineage, "scoped_support", successor.support_with_receipt_id):
        history = lineage.audit_lineage(target, graph, sources, verified)
    retry = successor.audit_retry(read(source_file(runner, "trusted-publication-retry.json")), native,
                                 actors["publication"]["writer_container_id"], sources["publication"], target)
    return receipt_path, receipt, evidence, history, retry


def adopted_worker(task, targets, jobs, runner, trial_id):
    require(os.environ.get("LEDGERFLOW_AMOUNT_MODE") == "approved_repair", "The exact adopted source worker is required")

    def enrolled_agent(*, name):
        require(name == "oracle", "A foreign legacy agent was requested by the correction template")
        return AgentConfig(import_path=AGENT)

    with patch.object(successor, "AgentConfig", enrolled_agent):
        asyncio.run(successor.native_worker(task, targets, jobs, runner, UUID(trial_id)))


def run(issuance, pin, registry, batch, stage, output, clock):
    require(output.parent == stage.parent == LOCAL and output != stage and not output.exists() and not stage.exists()
            and clock.is_relative_to(LOCAL) and not clock.exists() and not clock.is_relative_to(output) and not clock.is_relative_to(stage),
            "Use fresh disjoint adopted correction preparation, native output and clock paths")
    authority, population, fixture, mode, source, recipe, _ = case_source(issuance, pin, registry, batch)
    archive = source_file(issuance, "changes.json")
    require(mode == "approved_repair" and tagged(archive) == authority.origin.replay_input_sha256 == recipe["bundle_sha256"],
            "The correction worker input must be the exact adopted bundle and origin")
    context = preflight(fixture, batch, population, archive.read_bytes())
    task, targets, plan, target, driver_text = context
    require(plan["task_lock_digest"] == authority.fixture_task_lock_sha256, "The protected correction task lock differs from the active registration")
    stage.mkdir()
    driver = stage / "driver.py"
    driver.write_text(driver_text, encoding="utf-8", newline="\n")
    env = {"LEDGERFLOW_AMOUNT_MODE": mode, "LEDGERFLOW_AMOUNT_PREPARED_SOURCE": str(source),
           "LEDGERFLOW_AMOUNT_PREPARED_SHA256": recipe["replay_inventory_sha256"], "LEDGERFLOW_AMOUNT_ORDINARY_DRIVER": str(driver),
           "LEDGERFLOW_AMOUNT_DRIVER_SHA256": tagged(driver)}
    monitor = LedgerFlowClockMonitor(clock, issuance, output)
    checked = []

    def reopen(selected_stage, observed_output):
        require(selected_stage == fixture.parent and observed_output == output, "Native correction closure changed its exact scope")
        checked.append(published(output, fixture, target, authority))

    try:
        monitor.preflight()
        monitor.enter_native()
        with (patch.dict(os.environ, env), patch.multiple(successor, read_context=lambda _: (task, targets, plan), reread=reopen,
                                                          __spec__=SimpleNamespace(name=WORKER_MODULE),
                                                          ORIGIN_ASSERTION=plan["originating_assertion"])):
            successor.launch(fixture.parent, output)
        monitor.before_publish()
    finally:
        monitor.finish()
    (receipt_path, receipt, evidence, history, retry), = checked
    capture = evidence.capture
    closure = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": capture.trial_id,
               "native_result_sha256": capture.result_sha256, "native_compose_project": capture.compose_project,
               "native_application_inventory_sha256": recipe["replay_inventory_sha256"], "protected_sources_sha256": capture.sources_sha256,
               "ordinary_artifacts_sha256": capture.ordinary_files_sha256, "observed_teardown": receipt["cleanup"]}
    digest = verify_named_trial(authority, evidence, closure, population)
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-adopted-publication-case-v1", "batch": batch,
                         "enrollment": asdict(authority), "native_closure_sha256": digest, "native_closure": closure,
                         "native_receipt_sha256": tagged(receipt_path), "clock_receipt_sha256": tagged(clock), "publication_lineage": history,
                         "trusted_publisher_retry": retry, "case_outcomes": {receipt["originating_assertion"]: True}, "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    command = modes.add_parser("run")
    for name in ("issuance", "registry", "stage", "output", "clock"):
        command.add_argument(f"--{name}", type=Path, required=True)
    command.add_argument("--pin", required=True)
    command.add_argument("--batch", choices=BATCHES, required=True)
    worker = modes.add_parser("worker")
    for name in ("task", "targets", "jobs", "runner"):
        worker.add_argument(f"--{name}", type=Path, required=True)
    worker.add_argument("--trial-id", required=True)
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "worker":
        adopted_worker(**args)
    else:
        print(run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in args.items()}))
