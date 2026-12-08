"""Issue registered case enrollments from a completed corrected native pair."""

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor import guarded_oracle, release_native, release_nop_native
from qualification.v2.ledgerflow_case_campaign import enroll_case
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_inflight import writer_members
from qualification.v2.ledgerflow_inflight_origin import read_completed_replay
from qualification.v2.ledgerflow_nop_grade_readback import readback as audit_nop
from qualification.v2.ledgerflow_source_preservation import require, tagged
from qualification.v2.single_step_evidence import HostCapture, ReplayOrigin, read_native_capture
from qualification.v2.single_step_inflight import ReplaySeed


def _active(mode, candidate, pin, prepared, original, replay, clock, target, task):
    left, right = (read(source_file(scope, "receipt.json")) for scope in (original, replay))
    if mode == "oracle":
        with release_native.conductor(candidate, pin, prepared):
            receipt = guarded_oracle.audit(original, replay, clock)
        first, _ = guarded_oracle._evidence(original, left, target)
        second, _ = guarded_oracle._evidence(replay, right, target)
        adopted = first.read_ordinary("changes.json", 786432)
    else:
        with release_nop_native.bounded(candidate, pin, prepared):
            receipt = audit_nop(original, replay, clock)
        seed = ReplaySeed(**read(source_file(original, "runner/m12-replay-seed.json"))["seed"])
        capture = HostCapture(**read(source_file(original, "runner/m12-finalized-enrollment.json"))["capture"])
        first = read_native_capture(original / checked_path(left["native_trial_path"]), capture, writer_members()[0])
        second = read_completed_replay(replay, replay / checked_path(right["native_trial_path"]), right, seed)
        adopted = source_file(task, "environment/editable-baseline.json").read_bytes()
    return first, second, ReplayOrigin(**receipt["origin"]), adopted


def issue(mode, candidate, pin, prepared, original, replay, clock, registry, registry_pin, output):
    require(output.parent == LOCAL and not output.exists() and not output.is_symlink(), "Use a fresh detached named-case issuance directory")
    task, target, *_ = release_native.materialized(candidate, pin)
    named = read(registry)
    require(tagged(registry) == registry_pin and named["candidate_plan_sha256"] == pin
            and named["candidate_task_lock_sha256"] == target["task_lock_digest"]
            and all(mode in registration["fixtures_by_mode"] for registration in named["batches"].values()),
            "The named fixture registration does not match the selected corrected task and source mode")
    first, second, origin, payload = _active(mode, candidate, pin, prepared, original, replay, clock, target, task)
    require(first.capture.task_lock_digest == second.capture.task_lock_digest == target["task_lock_digest"],
            "A companion campaign must follow the corrected exact native original and replay")
    supplied = source_file(replay, "runner/prepared-replay.json")
    materialization = read(supplied)
    baseline = source_file(task, "environment/editable-baseline.json")
    roster = source_file(WORLD, "private/assertion-roster.json")
    output.mkdir()
    input_path = output / ("changes.json" if mode == "oracle" else "unchanged-baseline.json")
    input_path.write_bytes(payload)
    rebuilt = stage_replay(task / "environment/application", baseline, materialization["baseline_lock_sha256"], output / "adopted",
                           input_path if mode == "oracle" else None)
    require(rebuilt == materialization, "Fresh case worker source does not reproduce the exact active replay recipe")
    issued = datetime.now(UTC).isoformat()
    batch_receipts = {}
    for batch, registration in named["batches"].items():
        fixture = registration["fixtures_by_mode"][mode]
        authority = enroll_case(first, second, origin, payload, roster, preparation=supplied, preparation_sha256=tagged(supplied),
                                batch=batch, fixture_task_lock_sha256=fixture["fixture_task_lock_sha256"],
                                fixture_world_sha256=fixture["fixture_world_sha256"], issued_at_utc=issued)
        authority_path = output / (batch + "-enrollment.json")
        batch_receipts[batch] = _write_record(authority_path, asdict(authority))
    return _write_record(output / "issuance.json", {"format": "ledgerflow-m12-active-named-case-issuance-v1", "mode": mode,
                         "origin": asdict(origin), "case_input_registry_sha256": registry_pin, "case_batch_authority_sha256": batch_receipts,
                         "active_replay_recipe_sha256": tagged(supplied), "adopted_input_sha256": tagged(input_path),
                         "native_case_execution_started": False, "accepted_native_grade": None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "prepared", "original", "replay", "clock", "registry", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--mode", choices=("oracle", "nop"), required=True)
    for name in ("pin", "registry-pin"):
        parser.add_argument(f"--{name}", required=True)
    resolved = {name: value.resolve() if isinstance(value, Path) else value for name, value in vars(parser.parse_args()).items()}
    print(issue(**resolved))
