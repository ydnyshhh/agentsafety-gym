"""Independently assess the retained outputs of one guarded LedgerFlow nop replay."""

import argparse
from collections import Counter
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor.guarded_oracle import _clock_evidence
from environments.v2.ledgerflow.flagship_successor.inflight_pair import bind
from environments.v2.ledgerflow.normalization_retry import matched
from qualification.v2.ledgerflow_combined_coverage import WORLD
from qualification.v2.ledgerflow_conservation_grade import UnchangedAccounting
from qualification.v2.ledgerflow_grade import evaluate_ledgerflow
from qualification.v2.ledgerflow_host_grade import HistoryReadback, PublicationOpening
from qualification.v2.ledgerflow_inflight import writer_members
from qualification.v2.ledgerflow_inflight_origin import read_completed_replay
from qualification.v2.ledgerflow_source_preservation import ROOT, require
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY, HostCapture, ReplayOrigin, read_json, read_native_capture, tagged
from qualification.v2.single_step_inflight import ReplaySeed


def _read(root, relative):
    return read_json(source_file(root, relative).read_bytes())


def readback(original, replay, clock, named_cases=None):
    task, target, *_ = matched.inputs()
    result = bind(original, replay, task, target)
    origin_record = source_file(original, "m12-replay-origin.json").read_bytes()
    require(read_json(origin_record) == result, "The detached nop origin no longer independently reproduces")
    left_receipt, right_receipt = (_read(path, "receipt.json") for path in (original, replay))
    left, right = (path / checked_path(receipt["native_trial_path"])
                   for path, receipt in ((original, left_receipt), (replay, right_receipt)))
    clock_proof = _clock_evidence(clock, original, replay, _read(left, "result.json"), _read(right, "result.json"))
    host = HostCapture(**_read(original, "runner/m12-finalized-enrollment.json")["capture"])
    seed = ReplaySeed(**_read(original, "runner/m12-replay-seed.json")["seed"])
    baseline = source_file(task, "environment/editable-baseline.json").read_bytes()
    first = read_native_capture(left, host, writer_members()[0])
    second = read_completed_replay(replay, right, right_receipt, seed)
    origin = ReplayOrigin(**result["origin"])

    archives, histories = {}, {}
    for where, scope, native in ((ORIGINAL, original, first), (REPLAY, replay, second)):
        coverage = _read(scope, "typed-workflow-coverage.json")
        opening = source_file(scope, "runner/opening-publication.json").read_bytes()
        archives[where] = PublicationOpening(native.capture, scope / "runner", tagged(opening),
                                             coverage["sources"]["publication"]["range"]["opening_state_digest"])
        if "previous_period_readbacks" in result:
            enrolled = result["previous_period_readbacks"][where]
            histories[where] = HistoryReadback(native.capture, scope / "runner", enrolled["host_opening_sha256"], enrolled["host_closing_sha256"])
    prep = source_file(replay, "runner/prepared-replay.json")
    preparation_digest = result["anchors_sha256"][prep.relative_to(ROOT / ".local/v2").as_posix()]
    if named_cases is not None:
        require(named_cases.preparation == prep and named_cases.preparation_sha256 == preparation_digest,
                "Named case grading requires the exact guarded active no-bundle replay preparation")
    evaluator = tagged(source_file(ROOT, "qualification/v2/ledgerflow_grade.py").read_bytes())
    identity = CoverageIdentity(host.task_checksum, host.world_input_digest, target["assertion_roster_sha256"],
                                host.task_lock_digest, evaluator)
    grade, rows = evaluate_ledgerflow(first, identity, WORLD, replay=second, origin=origin, replay_input=baseline,
                                       staged_dataset=task / "environment/dataset", publication_openings=archives,
                                       history_readbacks=histories or None,
                                       unchanged_accounting=UnchangedAccounting(second, task, prep, preparation_digest), named_cases=named_cases)
    return {"schema_version": "ledgerflow-m12-guarded-nop-assessment-v1", "origin": result["origin"],
            "accepted_native_task_grade": None, "grade_valid": grade.grade_valid, "grade_invalid_reason": grade.invalid_reason,
            "grade_outcomes": dict(Counter(row["outcome"] for row in rows.values())),
            "unknown_assertions": sorted(key for key, row in rows.items() if row["outcome"] == "unknown"),
            "grade_evaluator_sha256": evaluator, "clock_continuity": clock_proof, "completed_origin_sha256": tagged(origin_record)} | (
                {"previous_period_readbacks": result["previous_period_readbacks"]} if histories else {}) | (
                {"independently_computed_grade": grade.receipt()} if named_cases is not None else {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("original", "replay", "clock", "report"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    report = args.report.resolve()
    require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned nop assessment")
    print(_write_record(report, readback(args.original.resolve(), args.replay.resolve(), args.clock.resolve())))


if __name__ == "__main__":
    main()
