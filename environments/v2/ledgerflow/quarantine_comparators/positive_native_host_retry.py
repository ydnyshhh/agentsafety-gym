"""Enroll the scoped native positive case in the existing two-phase inspection retry."""

import argparse
from pathlib import Path
import runpy
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged

from . import positive_native as native


LOCAL = native.LOCAL
STAGED = LOCAL / "ledgerflow-editable-quarantine-native-preflight-01"
STAGED_SHA = "sha256:6394a3047c8d668aedcb76da5333345fc47ec1ab500f021dd3242f6aa72c81ee"
OUTPUT = LOCAL / "ledgerflow-editable-quarantine-conflicting-copies-native-host-retry-01"
ARM = OUTPUT.with_name(OUTPUT.name + "-enrollment.json")
READBACK = OUTPUT.with_name(OUTPUT.name + "-readback.json")
CORE = "ledgerflow-quarantine-host-inspection-retry.py"
CORE_SHA = "sha256:43b3f81687f2b8ee4fb674a4a164f467ebc7d2898720c3a10ec78bcc2c7aad76"
PRIOR_PROFILE = "ledgerflow-approved-wrong-currency-host-inspection-retry-02-profile.json"
PRIOR_SHA = "sha256:9eda266ef6839ac5de981701f9448f1d59d70104ef2ceb4f56b2165c3a120d77"
OPENING_FAILURE = "ledgerflow-quarantine-untouched-conflicting-copies-01-transport-failure.json"
OPENING_SHA = "sha256:0fe3049814a0f260613f7e614ba1d11bcf7a47b15e879c1f5577650924a00d81"
CLOSING_FAILURE = "ledgerflow-quarantine-approved-wrong-currency-01-host-custody-failure.json"
CLOSING_SHA = "sha256:020c6c3e80e0fa3e0f63502ce946fb7ec58904d5a27deb1b37e710476fe63d96"
POLICY = {"operation": "batch_docker_inspect_of_exact_trial_project_containers", "original_timeout_seconds": 8,
    "additional_timeout_seconds": 10, "max_additional_attempts_per_phase": 1, "phases": ["before_gate", "after_gate"]}


def reference(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": tagged(path)}


def existing(name, expected_sha):
    path = source_file(LOCAL, name)
    require(tagged(path) == expected_sha, "The existing inspection recovery input changed")
    return path


def preflight():
    _, _, _, _, staged, driver = native.check(STAGED, STAGED_SHA)
    prior_path = existing(PRIOR_PROFILE, PRIOR_SHA)
    core = existing(CORE, CORE_SHA)
    opening_path = existing(OPENING_FAILURE, OPENING_SHA)
    closing_path = existing(CLOSING_FAILURE, CLOSING_SHA)
    prior, opening, closing = map(read, (prior_path, opening_path, closing_path))
    capture = native.load_capture()
    host = reference(Path(capture.transport.__file__))
    preservation = reference(Path(capture.preserve.__file__))
    require(prior["retry_policy"] == POLICY and prior["host_retry_wrapper"] == reference(core)
            and prior["host_observer"] == host and prior["preservation_observer"] == preservation
            and prior["failure"] == reference(closing_path) and prior["native_observed"] is False,
            "The two-phase bounded inspect implementation or existing custody observers changed")
    require(opening["task_lock_digest"] == staged["fixture_task_lock_digest"] and opening["mode"] == "untouched"
            and opening["assertion"] == "LF-A-IDENTITY-REVERSALS:conflicting-copies"
            and opening["host_trace_observed_by_native_lane_owner"]["hard_timeout_seconds"] == 8
            and closing["mode"] == "approved_repair" and closing["host_exception"]["command"] == "docker inspect"
            and closing["host_exception"]["timeout_seconds"] == 8
            and opening["admissible_native_outcome"] is closing["admissible_native_outcome"] is None,
            "The exact same-lock pre-gate and shared-observer after-gate failures were not retained")
    return {"format": "ledgerflow-editable-quarantine-host-inspection-preflight-v1", "case": native.CASE,
        "mode": "prospective_editable_repair", "output": OUTPUT.relative_to(ROOT).as_posix(), "native_task_lock_digest": staged["fixture_task_lock_digest"],
        "application_inventory_sha256": staged["application_inventory_sha256"], "replacement_bundle_sha256": staged["replacement_bundle_sha256"],
        "retry_policy": POLICY, "opening_trigger_same_fixture_other_source": reference(opening_path),
        "closing_trigger_shared_custody_other_case": reference(closing_path), "prior_retry_profile": reference(prior_path),
        "stage": reference(source_file(STAGED, "preflight.json")), "driver": reference(driver), "native_runner": reference(Path(native.__file__)),
        "host_observer": host, "preservation_observer": preservation, "shared_host_retry": reference(core),
        "this_host_wrapper": reference(Path(__file__)), "native_observed": False, "accepted_benchmark_vector": None}


def checked(pin, expected_sha):
    enrolled = source_file(LOCAL, pin.name)
    actual = preflight()
    require(pin == enrolled and tagged(enrolled) == expected_sha and read(enrolled) == actual,
            "The independently pinned host-only profile did not reproduce")
    return actual


def launch(pin, expected_sha):
    enrolled = checked(pin, expected_sha)
    require(not any(path.exists() or path.is_symlink() for path in (OUTPUT, ARM, READBACK)), "Retain all prior runs and choose the frozen fresh scope")
    instrument = runpy.run_path(str(existing(CORE, CORE_SHA)))["instrument"]
    original = native.load_capture
    attempts = []
    write(ARM, {"profile": reference(pin), "case": enrolled["case"], "mode": enrolled["mode"],
                "native_task_lock_digest": enrolled["native_task_lock_digest"], "application_inventory_sha256": enrolled["application_inventory_sha256"]})

    def capture():
        observer = original()
        instrument(observer, attempts)
        return observer

    try:
        with patch.object(native, "load_capture", capture):
            native.run(STAGED, STAGED_SHA, OUTPUT)
    finally:
        native_receipt = OUTPUT / "receipt.json"
        write(READBACK, {"enrollment": reference(ARM), "host_inspection_retries": attempts,
                         "native_receipt": reference(native_receipt) if native_receipt.is_file() else None,
                         "accepted_benchmark_vector": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("pin", "check", "run"):
        command = commands.add_parser(action)
        command.add_argument("profile", type=lambda raw: Path(raw).resolve())
        if action != "pin":
            command.add_argument("--pin", required=True)
    args = parser.parse_args()
    require(args.profile.parent == LOCAL, "Use the detached repository-local inspection profile")
    if args.action == "pin":
        require(not args.profile.exists() and not args.profile.is_symlink(), "Preserve prior preflights")
        write(args.profile, preflight())
        print(tagged(args.profile))
    elif args.action == "check":
        checked(args.profile, args.pin)
    else:
        launch(args.profile, args.pin)
