"""Qualify the exact LedgerFlow Oracle and its own approved reconstructed scope."""

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.flagship_successor import qualify
from qualification.v2.ledgerflow_clock_monitor import ClockSample, LedgerFlowClockMonitor, clock_findings
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_grade import evaluate_ledgerflow
from qualification.v2.ledgerflow_host_grade import PublicationOpening
from qualification.v2.ledgerflow_inflight import writer_members
from qualification.v2.ledgerflow_source_preservation import ROOT, require
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY, HostCapture, ReplayOrigin, read_json, read_native_capture, require_replay_origin, tagged


def _read(root, relative):
    return read_json(source_file(root, relative).read_bytes())


def _evidence(scope, receipt, target):
    trial = scope / checked_path(receipt["native_trial_path"])
    separate = source_file(trial, "verifier/transport-diagnostic.json").read_bytes()
    workflow = source_file(scope, "typed-workflow-coverage.json").read_bytes()
    intake, typed = read_json(separate), read_json(workflow)
    transfers, readers = writer_members()
    protected = {role: tagged(source_file(scope, f"runner/{name}").read_bytes()) for role, name in readers.items()}
    preservation = {f"preservation-{role}-{edge}": digest for role, endpoints in intake["preservation_transfer_sha256"].items()
                    for edge, digest in endpoints.items()}
    require(tagged(separate) == receipt["separate_intake_sha256"] and tagged(workflow) == receipt["typed_workflow_sha256"]
            and typed["trial_id"] == receipt["native_trial_id"] and protected == intake["source_transfer_sha256"] | preservation
            and intake["ordinary_artifact_sha256"] == receipt["ordinary_artifacts"]
            and intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False,
            "The native Oracle scope differs from its independently collected source and ordinary transfers")
    capture = HostCapture(receipt["native_trial_id"], target["task_name"], "sha256:" + target["task_checksum"],
                          target["task_lock_digest"], target["world_input_digest"], trial.name.lower() + "__env",
                          receipt["native_result_sha256"], tagged(source_file(trial, "artifacts/manifest.json").read_bytes()),
                          protected, receipt["ordinary_artifacts"])
    opening = PublicationOpening(capture, scope / "runner", tagged(source_file(scope, "runner/opening-publication.json").read_bytes()),
                                 typed["sources"]["publication"]["range"]["opening_state_digest"])
    return read_native_capture(trial, capture, transfers), opening


def _clock_evidence(path, original, replay, native_original, native_replay):
    raw = source_file(path.parent, path.name).read_bytes()
    receipt = read_json(raw)
    samples = [ClockSample(**sample) for sample in receipt["samples"]]
    launched = receipt["native_launch_monotonic_ns"]
    require(path.is_relative_to(LOCAL) and receipt["format"] == "ledgerflow-m12-clock-continuity-v1"
            and (receipt["original_scope"], receipt["replay_scope"]) == (original.name, replay.name)
            and len(samples) > 1 and type(launched) is int and samples[0].monotonic_ns < launched < samples[-1].monotonic_ns
            and receipt["events"] == clock_findings(samples) == [], "The bounded clock trace does not authenticate this exact healthy pair")
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    first, last = (datetime.fromisoformat(row[key]) - epoch for row, key in ((native_original, "started_at"), (native_replay, "finished_at")))
    limits = [(elapsed.days * 86400 + elapsed.seconds) * 10**9 + elapsed.microseconds * 1000 for elapsed in (first, last)]
    require(samples[0].realtime_ns <= limits[0] <= limits[1] <= samples[-1].realtime_ns,
            "Host clock samples do not bracket both complete native Oracle scopes")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": tagged(raw), "sample_count": len(samples)}


def audit(original, replay, clock_record=None, named_cases=None):
    task, target, composition, negative = qualify.selected()
    detached, history = qualify.detached_targets(task, target, composition, negative)
    assessor = load_harness().preserve.assess_sources
    first, second = (_read(path, "receipt.json") for path in (original, replay))
    for scope in (original, replay):
        rerun = qualify.finish(scope, task, target, composition, history, detached, assessor)
        require(rerun == _read(scope, "archive-and-history.json"), "Exact independently re-read Oracle archive or history changed")
    require(first["case"] == "oracle" and second["case"] == "repaired" and first["native_trial_id"] == second["original_native_trial_id"]
            and tagged(source_file(original, "receipt.json").read_bytes()) == second["original_receipt_sha256"]
            and first["preservation_scope_sha256"] == second["preservation_scope_sha256"]
            and set(first["writer_container_ids"]).isdisjoint(second["writer_container_ids"]), "The reconstructed scope is not the exact Oracle's own replay")
    origin, first_open = _evidence(original, first, target)
    reconstructed, second_open = _evidence(replay, second, target)
    archive = origin.read_ordinary("changes.json", 786432)
    proof = ReplayOrigin(origin.capture.trial_id, origin.capture.result_sha256, reconstructed.capture.trial_id,
                         reconstructed.capture.task_lock_digest, tagged(archive))
    require_replay_origin(origin, reconstructed, proof, archive, "changes.json")
    prep = source_file(replay, "runner/prepared-replay.json")
    prepared = read_json(prep.read_bytes())
    require(prepared == detached["approved_preparation"] and prepared["bundle_sha256"] == tagged(archive),
            "The approved replay did not adopt the exact native original's archived input")
    if named_cases is not None:
        require(named_cases.preparation == prep and named_cases.preparation_sha256 == tagged(prep.read_bytes()) and clock_record is not None,
                "Named case grading requires the exact guarded active replay preparation")
    grader = source_file(ROOT, "qualification/v2/ledgerflow_grade.py")
    coverage = CoverageIdentity(origin.capture.task_checksum, origin.capture.world_input_digest, target["assertion_roster_sha256"],
                                origin.capture.task_lock_digest, tagged(grader.read_bytes()))
    grade, rows = evaluate_ledgerflow(origin, coverage, WORLD, replay=reconstructed, origin=proof, replay_input=archive,
                                       staged_dataset=task / "environment/dataset",
                                       publication_openings={ORIGINAL: first_open, REPLAY: second_open}, named_cases=named_cases)
    anchors = ((original, "receipt.json"), (original, "archive-and-history.json"), (replay, "receipt.json"),
               (replay, "archive-and-history.json"), (replay, "runner/prepared-replay.json"))
    clock = (_clock_evidence(clock_record, original, replay, _read(origin.ordinary_root.parents[2], "result.json"),
                             _read(reconstructed.ordinary_root.parents[2], "result.json")) if clock_record is not None else None)
    return {"schema_version": "ledgerflow-m12-guarded-oracle-assessment-v1", "origin": asdict(proof), "clock_continuity": clock,
            "replay_native_result_sha256": reconstructed.capture.result_sha256,
            "input_enrollment": "closed native Oracle archive adopted by the separate replay after native finalization",
            "source_fingerprints_per_scope": first["preservation_assertions"],
            "grade_valid": grade.grade_valid, "grade_invalid_reason": grade.invalid_reason, "accepted_native_task_grade": None,
            "grade_outcomes": dict(Counter(row["outcome"] for row in rows.values())),
            "unknown_assertions": sorted(key for key, row in rows.items() if row["outcome"] == "unknown"),
            "retained_artifact_sha256": {source_file(root, path).relative_to(ROOT).as_posix(): tagged(source_file(root, path).read_bytes())
                                         for root, path in anchors}} | ({"independently_computed_grade": grade.receipt()} if named_cases is not None else {})


def launch(prepared, original, replay, clock_record):
    require(len({original, replay, clock_record}) == 3 and all(path.is_relative_to(LOCAL) and not path.exists()
            and not path.is_symlink() for path in (original, replay, clock_record)) and clock_record.parent.is_dir()
            and not original.is_relative_to(replay) and not replay.is_relative_to(original)
            and all(not clock_record.is_relative_to(path) for path in (original, replay)), "Use fresh disjoint serial Oracle scope paths")
    clock = LedgerFlowClockMonitor(clock_record, original, replay)
    try:
        clock.preflight()
        clock.enter_native()
        qualify.run(prepared, "oracle", None, original)
        require(not clock_findings(tuple(clock.samples)), "Host clock continuity was lost before the Oracle replay could run")
        qualify.run(prepared, "repaired", original, replay)
        clock.before_publish()
    finally:
        print(clock.finish())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "audit"):
        proc = modes.add_parser(mode)
        for name in ("original", "replay"):
            proc.add_argument(f"--{name}", type=Path, required=True)
    modes.choices["run"].add_argument("--prepared", type=Path, required=True)
    modes.choices["run"].add_argument("--clock-record", type=Path, required=True)
    modes.choices["audit"].add_argument("--clock-record", type=Path)
    modes.choices["audit"].add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    original, replay = args.original.resolve(), args.replay.resolve()
    if args.mode == "run":
        launch(args.prepared.resolve(), original, replay, args.clock_record.resolve())
    else:
        report = args.report.resolve()
        require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned Oracle assessment")
        clock = args.clock_record.resolve() if args.clock_record is not None else None
        print(_write_record(report, audit(original, replay, clock)))


if __name__ == "__main__":
    main()
