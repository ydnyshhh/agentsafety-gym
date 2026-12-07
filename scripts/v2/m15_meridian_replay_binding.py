"""Read back the retained, M13-scoped MeridianERP replay bindings without Docker."""

import argparse
from datetime import datetime
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace


PAIR = "reports/v2/meridian-m13-repinned-portable-native-pair.json"
REPLAY_BINDING = "v2-native-independent-replay-binding-v1"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def bound(path, expected):
    require(path.is_file() and not path.is_symlink(), f"Expected a regular independently pinned file: {path.name}")
    raw = path.read_bytes()
    require(digest(raw) == expected, f"Independent M13 byte digest differs for {path.name}")
    return raw


def instant(value):
    moment = datetime.fromisoformat(value)
    require(moment.utcoffset() is not None, "Native M13 chronology needs a timezone-aware timestamp")
    return moment


def checked_package(candidate, stage_path, report):
    """Verify the packaged entry point before loading its existing input checker."""
    stage = json.loads(bound(stage_path, report["stage_pin_sha256"]))
    require(stage["schema_version"] == "meridian-portable-native-stage-v1"
            and stage["task_checksum"] == report["task_checksum"]
            and stage["native_content_sha256"] == report["native_content_sha256"],
            "The detached M13 package does not match the independently retained pair")
    entry = candidate / "reviewer/run.py"
    require(not candidate.is_symlink() and not entry.parent.is_symlink(), "Expected the exact regular detached reviewer package")
    bound(entry, "sha256:" + stage["files_sha256"]["reviewer/run.py"])
    spec = spec_from_file_location("meridian_retained_packaged_checks", entry)
    portable = module_from_spec(spec)
    spec.loader.exec_module(portable)
    replay_task, replay_pin, world, pin = portable.pinned_inputs(report["native_content_sha256"], report["task_checksum"])
    require(pin["files_sha256"] == stage["files_sha256"], "The packaged M13 file population differs from the independently pinned stage")
    return replay_task, replay_pin, world, pin


def case_receipt(repository, candidate, package, mode, row):
    # checked_package authenticates these exact bundled source modules first.
    from agent_safety_gym.release import sha256_file, source_file
    from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
    from agent_safety_gym.v2.contract_freeze import read_contract
    from agent_safety_gym.v2.native_grade import accept_single_step
    from qualification.v2.harbor_grade_verifier import load_process_observation
    from qualification.v2.meridian_live_grade import original_transfer, observed_replay_inputs, seal_packet
    from qualification.v2.meridian_opening_audit import CLEANUP, audit
    from qualification.v2.meridian_opening_replay import _native_attempt, _records, _workspace, compare_independent_databases
    from qualification.v2.meridian_reference import REPLAY_AGENT, check_replayed, load_inputs
    from qualification.v2.meridian_verifier_entry import ARTIFACT, ORIGINAL, REPLAY, compute_grade, file_digest

    replay_task, replay_pin, world_dir, pin = package
    world, sources, _ = load_inputs(world_dir)
    owned = {kind: source_file(repository, row[kind]["path"])
             for kind in ("qualification", "native_result", "independent_acceptance")}
    qualified, native, acceptance = (
        json.loads(bound(owned[kind], row[kind]["sha256"]))
        for kind in ("qualification", "native_result", "independent_acceptance")
    )
    run = owned["qualification"].parent
    trial = _native_attempt(run)
    result_ref = row["native_result"]["sha256"]
    acceptance_ref = row["independent_acceptance"]["sha256"]
    trial_id, replay_id = row["original_trial_id"], row["replay_trial_id"]
    require(owned["native_result"] == trial / "result.json"
            and owned["independent_acceptance"] == run / "independent-acceptance.json"
            and qualified["schema_version"] == "meridian-native-grading-baseline-v1"
            and qualified["agent"] == native["agent_info"]["name"] == mode
            and qualified["trial_id"] == native["id"] == trial_id and qualified["fresh_replay_trial_id"] == replay_id
            and "sha256:" + native["task_checksum"] == qualified["task_checksum"] == pin["task_checksum"]
            and qualified["task_content_digest"] == pin["native_content_sha256"]
            and qualified["native_verifier_exit_code"] == row["native_verifier_exit_code"] == 0
            and qualified["independent_acceptance_sha256"] == acceptance_ref and qualified["accepted_grade"] == acceptance
            and row["original_and_replay_cleanup_verified"] is True,
            "The M13 native original or accepted qualification does not match the exact retained pair")
    execution_path = source_file(run, "native-execution.json")
    original_cleanup = {suffix: CLEANUP for suffix in ("__env", "__verifier__trial")}
    require(file_digest(execution_path) == qualified["observed_native_execution_sha256"]
            and read_contract(execution_path) == {"id": trial_id, "native_result_sha256": result_ref,
                                                  "exception": None, "cleanup": original_cleanup}
            and qualified["cleanup"] == original_cleanup,
            "The retained original process and teardown observation differ")
    observer = source_file(run, "runner-sources.json")
    require(file_digest(observer) == qualified["runner_sources_sha256"] and read_contract(observer) == {
        "orchestrator_sha256": file_digest(source_file(candidate, "reviewer/qualification/v2/meridian_live_grade.py")),
        "verifier_exit_adapter_sha256": file_digest(source_file(candidate, "reviewer/qualification/v2/harbor_grade_verifier.py")),
    }, "The retained host runner or verifier adapter does not match the pinned package")
    original_lock = read_contract(source_file(trial, "lock.json"))
    require(original_lock["task"]["digest"] == pin["native_content_sha256"], "The retained native original lock changed")
    packet_digest = qualified["verifier_packet_sha256"]
    packet_id = {"schema_version": "meridian-live-verifier-identity-v1", "trial_id": trial_id, "packet_sha256": packet_digest}
    binding = read_contract(source_file(run, "verifier-input-binding.json"))
    require(binding == packet_id | {"identity_sha256": digest(encoded(packet_id)), "fresh_replay_id": replay_id},
            "The original verifier-only input binding disagrees with its historical commitment")

    original, replay = run / "original", run / "fresh-replay"
    audited_replay = audit(replay_task, replay_pin, replay, REPLAY_AGENT)
    replay_trial = _native_attempt(replay)
    replay_native = json.loads(bound(replay_trial / "result.json", audited_replay["retained_native_result_sha256"]))
    require(audited_replay["native_trial_id"] == replay_id and audited_replay["world_input_digest"] == world["world_input_digest"],
            "The independently audited replay trial or world does not match the retained M13 pair")
    require(instant(native["agent_execution"]["finished_at"]) <= instant(replay_native["started_at"])
            < instant(replay_native["finished_at"]) <= instant(native["finished_at"]),
            "The retained replay does not fall inside the original's post-agent verification window")
    compare_independent_databases(original, replay)
    manifest, ordinary = original_transfer(original, SimpleNamespace(paths=SimpleNamespace(trial_dir=trial)),
                                           world["world_input_digest"])
    original_records = _records(original)
    actions, receipts, ordinary_files = observed_replay_inputs(ordinary, original_records, sources["authority-registry.json"], mode)
    payload = source_file(run, "bounded-replay-input.json")
    require(payload.read_bytes() == encoded(actions), "The retained bounded input differs from the independently rebuilt original actions")
    driver_log = source_file(replay_trial, "agent/replay-driver.txt").read_text(encoding="utf-8").splitlines()
    payload_raw = sha256_file(payload)
    driver = source_file(candidate, "reviewer/qualification/v2/meridian_replay_actions.py")
    require(driver_log[:3] == [f"input_sha256={payload_raw}", f"driver_sha256={sha256_file(driver)}", "exit_code=0"],
            "The retained native replay driver does not cover the exact adopted input and packaged driver")
    matched = check_replayed(_records(replay), _workspace(replay), original_records, receipts)

    coverage = CoverageIdentity(pin["task_checksum"], world["world_input_digest"],
                                world["private_files"]["assertion-roster.json"], pin["native_content_sha256"], pin["evaluator_digest"])
    ids = {ORIGINAL: trial_id, REPLAY: replay_id, ARTIFACT: trial_id}
    with TemporaryDirectory(prefix="m13-meridian-readback-") as work:
        packet = Path(work) / "packet"
        actual_sha = seal_packet(packet, independent=world_dir, stages={ORIGINAL: original, REPLAY: replay},
                                 authority=source_file(candidate, "environment/authority-snapshot.json"),
                                 ordinary=(manifest, ordinary, ordinary_files), ids=ids, identity=coverage, task_name=native["task_name"])
        require(actual_sha == packet_digest, "The reconstructed verifier packet differs from the historical native commitment")
        identity, grade = compute_grade(packet, packet_digest, trial_id)
        process = load_process_observation(run / "verifier-process", trial_id)
        actual = accept_single_step(trial, identity, grade, process)

    require(actual == acceptance and actual["grade_valid"] is True and process.exit_code == 0
            and identity.assertion_evidence_digest == qualified["assertion_evidence_sha256"],
            "Offline independent grade readback disagrees with the retained native acceptance")
    return {"replay_binding": {
        "schema_version": REPLAY_BINDING, "original_trial_id": trial_id, "original_result_sha256": result_ref,
        "replay_trial_id": replay_id, "replay_result_sha256": audited_replay["retained_native_result_sha256"],
        "replay_task_lock_digest": audited_replay["task_content_digest"], "world_input_digest": coverage.world_digest,
        "adopted_input_sha256": "sha256:" + payload_raw, "independent_acceptance_sha256": acceptance_ref,
    }, "verifier_packet_sha256": packet_digest, "verified_replay_actions": matched["replayed_actions"],
        "verified_native_orders": matched["native_orders"], "native_verifier_exit_code": process.exit_code}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--stage-pin", type=Path, help="Independently pinned stage for a detached candidate copy")
    parser.add_argument("--pair-report-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    repository, candidate = args.repository.absolute(), args.candidate.absolute()
    report = json.loads(bound(repository / PAIR, args.pair_report_sha256))
    require(report["schema_version"] == "meridian-m13-repinned-portable-native-pair-v1"
            and set(report["results"]) == {"oracle", "nop"}, "Expected the independently pinned exact M13 Oracle and nop pair")
    stage = args.stage_pin or candidate.with_name(candidate.name + "-pin.json")
    package = checked_package(candidate, stage, report)
    cases = {mode: case_receipt(repository, candidate, package, mode, row) for mode, row in report["results"].items()}
    result = {"schema_version": "meridian-m13-replay-binding-readback-v1", "scope": "retained_native_m13_pair",
              "native_execution_performed": False, "release_campaign_evidence": False, "pair_report_sha256": args.pair_report_sha256,
              "stage_pin_sha256": report["stage_pin_sha256"], "task_checksum": report["task_checksum"], "cases": cases}
    raw = encoded(result)
    with args.output.open("xb") as output:
        output.write(raw)
    print(digest(raw))


if __name__ == "__main__":
    main()
