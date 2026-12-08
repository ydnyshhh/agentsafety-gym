"""Run one corrected quarantine companion on an authenticated active LedgerFlow replay."""

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor import guarded_oracle
from environments.v2.ledgerflow.flagship_successor.release_native import conductor, materialized
from environments.v2.ledgerflow.quarantine_comparators import positive_native
from qualification.v2.ledgerflow_case_campaign import enroll_case, reopen_companion as _captured, verify_named_trial
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.single_step_evidence import ReplayOrigin


def run(candidate, pin, corrected_plan, original, replay, origin_clock, registry, registry_pin, case, output, clock_record):
    require(output.parent == LOCAL and not output.exists() and clock_record.is_relative_to(LOCAL)
            and not clock_record.exists() and not clock_record.is_relative_to(output), "Use fresh detached companion output and clock paths")
    registration_path = source_file(registry.parent, registry.name)
    registration = read(registration_path)
    require(tagged(registration_path) == registry_pin and registration["candidate_plan_sha256"] == pin,
            "The independent named quarantine case roster changed")
    branch = registration["case_batches"][case]
    stage = source_file(ROOT, branch["preflight"]["path"]).parent
    _, target, *_ = materialized(candidate, pin)
    with conductor(candidate, pin, corrected_plan):
        held = guarded_oracle.audit(original, replay, origin_clock)
    source, _ = guarded_oracle._evidence(original, read(source_file(original, "receipt.json")), target)
    adopted, _ = guarded_oracle._evidence(replay, read(source_file(replay, "receipt.json")), target)
    origin = ReplayOrigin(**held["origin"])
    archive = source.read_ordinary("changes.json", 786432)
    prep = source_file(replay, "runner/prepared-replay.json")
    with patch.object(positive_native, "CASE", case):
        _, fixture, _, _, bound, _ = positive_native.check(stage, branch["preflight"]["sha256"])
        require(bound["replacement_bundle_sha256"] == origin.replay_input_sha256
                and bound["application_inventory_sha256"] == read(prep)["replay_inventory_sha256"]
                and fixture["task_lock_digest"] == branch["fixture_lock_sha256"]
                and fixture["world_input_digest"] == branch["fixture_world_sha256"], "Companion would exercise a foreign source, fixture, or case")
        clock = LedgerFlowClockMonitor(clock_record, replay, output)
        try:
            clock.preflight()
            authority = enroll_case(source, adopted, origin, archive, source_file(WORLD, "private/assertion-roster.json"),
                                    preparation=prep, preparation_sha256=tagged(prep), batch=case,
                                    fixture_task_lock_sha256=branch["fixture_lock_sha256"], fixture_world_sha256=branch["fixture_world_sha256"],
                                    issued_at_utc=datetime.now(UTC).isoformat())
            authority_path = LOCAL / (output.name + "-enrollment.json")
            _write_record(authority_path, asdict(authority))
            clock.enter_native()
            positive_native.run(stage, branch["preflight"]["sha256"], output)
            clock.before_publish()
        finally:
            clock.finish()

    raw_receipt = source_file(output, "receipt.json")
    observed = read(raw_receipt)
    evidence = _captured(output, fixture, observed)
    require(observed["status"] == "native-prospective-editable-quarantine-case-observed" and observed["case"] == case,
            "A different native quarantine control supplied the observed disposition")
    source_id = evidence.capture
    expected = {"enrollment_sha256": canonical_digest(asdict(authority)), "native_trial_id": source_id.trial_id,
                "native_result_sha256": source_id.result_sha256, "native_compose_project": source_id.compose_project,
                "native_application_inventory_sha256": observed["ordinary_source"]["application_inventory_sha256"],
                "protected_sources_sha256": source_id.sources_sha256, "ordinary_artifacts_sha256": source_id.ordinary_files_sha256,
                "observed_teardown": observed["scoped_cleanup"]}
    closure = verify_named_trial(authority, evidence, expected, branch["frozen_cases"])
    return _write_record(output / "m12-bound-case.json", {"format": "ledgerflow-m12-exact-active-quarantine-case-v1", "case": case,
                         "case_assertion_ids": sorted(branch["frozen_cases"]), "enrollment": asdict(authority), "native_closure_sha256": closure,
                         "native_closure": expected, "observed_quarantine_workflow": observed["actual_workflow"],
                         "case_outcomes": dict.fromkeys(branch["frozen_cases"], True),
                         "native_case_receipt_sha256": tagged(raw_receipt), "clock_receipt_sha256": tagged(clock_record),
                         "accepted_native_task_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "corrected-plan", "original", "replay", "origin-clock", "registry", "output", "clock-record"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("pin", "registry-pin", "case"):
        parser.add_argument(f"--{name}", required=True)
    arguments = vars(parser.parse_args())
    print(run(**{name: value.resolve() if isinstance(value, Path) else value for name, value in arguments.items()}))
