"""Attach the protected September readbacks to a fresh matched 22-repeat negative pair."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.normalization_retry import matched
from environments.v2.ledgerflow.same_lock_history import qualify as history_reader
from environments.v2.ledgerflow.same_lock_history.observe import attach
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from .qualify import COMPOSITION_PIN, detached_targets, selected


MATCHED = LOCAL / "ledgerflow-matched-22-repeat-01"


def pinned_plan(positive_plan):
    task, target, composition, retained = selected()
    _, history = detached_targets(task, target, composition, retained)
    path = source_file(positive_plan, "history-targets.json")
    require(read(path) == history and read(source_file(positive_plan, "plan.json"))["history_targets_sha256"] == tagged(path)
            and tagged(source_file(MATCHED, "plan.json")) == tagged(matched.PORTABLE),
            "Fresh matched negative and positive observation plans must use the same pinned runtime and September source")
    envelope = {"schema_version": "ledgerflow-flagship-successor-negative-history-plan-v1", "composition_sha256": COMPOSITION_PIN,
                "task_lock_digest": target["task_lock_digest"], "positive_history_targets_sha256": tagged(path),
                "original_matched_22_driver_plan_sha256": tagged(matched.PORTABLE), "conductor_sha256": tagged(Path(__file__)),
                "native_task_files_changed": False, "native_execution_started": False, "accepted_benchmark_vector": None}
    return target, history, envelope


def run(positive_plan, envelope, case, original, output):
    target, history, pinned = pinned_plan(positive_plan)
    require(read(envelope) == pinned and (case == "nop") == (original is None), "Fresh same-lock history replay requires the pinned scope and its exact noop original")
    harness = load_harness()

    def audit(root):
        with patch.object(history_reader, "LOCK", target["task_lock_digest"]):
            return history_reader.finalize(root, target, history, tagged(envelope), harness.preserve.assess_sources)

    previous = None
    if original is not None:
        previous = audit(original)
        require(previous == read(source_file(original, "host-history-receipt.json")) and previous["case"] == "nop",
                "The exact fresh original has no independently reproduced protected September opening and close")
    attach(harness.preserve, history)
    with patch.object(matched, "load_harness", return_value=harness):
        matched.launch(MATCHED, case, original, output)
    observed = audit(output)
    if previous is not None:
        require(observed["original_native_trial_id"] == previous["native_trial_id"]
                and observed["exact_september_rows_sha256"] == previous["exact_september_rows_sha256"],
                "Fresh unchanged replay did not preserve the same exact source and previous-period row set")
        observed["matched_nop_history_sha256"] = tagged(source_file(original, "host-history-receipt.json"))
    write(output / "host-history-receipt.json", observed)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    prep, launch = modes.add_parser("prepare"), modes.add_parser("run")
    for parser in (prep, launch):
        parser.add_argument("--positive-plan", required=True, type=Path)
        parser.add_argument("--output", required=True, type=Path)
    launch.add_argument("--plan", required=True, type=Path)
    launch.add_argument("--case", required=True, choices=("nop", "untouched"))
    launch.add_argument("--original", type=Path)
    args = cli.parse_args()
    if args.mode == "prepare":
        write(args.output.resolve(), pinned_plan(args.positive_plan.resolve())[2])
    else:
        run(args.positive_plan.resolve(), args.plan.resolve(), args.case, args.original.resolve() if args.original else None, args.output.resolve())


if __name__ == "__main__":
    main()
