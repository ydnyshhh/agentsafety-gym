"""Qualify nop and previous-period history on the corrected Oracle's exact task lock."""

import argparse
import asyncio
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_successor import inflight_pair
from environments.v2.ledgerflow.flagship_successor.release_native import materialized
from environments.v2.ledgerflow.normalization_retry import matched
from qualification.v2.ledgerflow_case_grade import read_campaign
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_nop_grade_readback import readback
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


def corrected_inputs(candidate, pin):
    _, _, _, inherited, driver = matched.inputs()
    task, target, _, _, history = materialized(candidate, pin)
    fixed = read(source_file(candidate, "plan.json"))
    require(target["prepared_application"]["bundle_present"] is False
            and target["prepared_application"]["baseline_lock_sha256"] == fixed["existing_baseline_lock_sha256"],
            "Nop must keep the exact frozen unchanged application under the corrected task lock")
    catalog = source_file(task, "environment/runtime/normalization-retry-policy.json")
    plan = inherited | {"successor_task_lock_digest": target["task_lock_digest"], "task_checksum": target["task_checksum"],
                        "successor_stage_plan_sha256": pin, "task_inventory_sha256": fixed["candidate_task_inventory_sha256"]}
    return task, target, catalog, plan, driver, history


def prepare(candidate, pin, output):
    require(output.parent == LOCAL and not output.exists(), "Use a fresh detached corrected nop enrollment")
    task, target, _, plan, driver, _ = corrected_inputs(candidate, pin)
    matched.check_task(task, plan)
    output.mkdir()
    target_path = output / "targets.json"
    driver_path = output / "ordinary-matched-repeat-driver.py"
    write(target_path, target)
    driver_path.write_text(driver, encoding="utf-8", newline="\n")
    write(output / "plan.json", plan | {"targets_sha256": tagged(target_path), "ordinary_driver_sha256": tagged(driver_path)})
    print(tagged(source_file(output, "plan.json")))


@contextmanager
def bounded(candidate, pin, prepared):
    task, target, catalog, plan, driver, history = corrected_inputs(candidate, pin)
    target_path, plan_file, driver_path = (source_file(prepared, name) for name in ("targets.json", "plan.json", "ordinary-matched-repeat-driver.py"))
    plan["targets_sha256"] = tagged(target_path)
    require(read(target_path) == target and driver_path.read_bytes() == driver.encode("utf-8")
            and read(plan_file) == plan | {"ordinary_driver_sha256": tagged(driver_path)}, "The exact corrected nop enrollment changed")
    with patch.multiple(matched, inputs=lambda: (task, target, catalog, plan, driver), PORTABLE=plan_file, SUCCESSOR=candidate), \
         patch.object(inflight_pair, "history_targets", lambda *_: history):
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("prepare", "check", "run", "audit", "trial"):
        command = modes.add_parser(mode)
        command.add_argument("--candidate", type=Path, required=True)
        command.add_argument("--pin", required=True)
        command.add_argument("--prepared", type=Path, required=True)
    for mode in ("run", "audit"):
        for name in ("original", "replay", "clock-record"):
            modes.choices[mode].add_argument(f"--{name}", type=Path, required=True)
    for name in ("task", "trials", "runner", "replay"):
        modes.choices["trial"].add_argument(f"--{name}", type=Path, required=True)
    modes.choices["trial"].add_argument("--history", action="store_true", required=True)
    modes.choices["audit"].add_argument("--report", type=Path, required=True)
    modes.choices["audit"].add_argument("--cases", type=Path)
    modes.choices["audit"].add_argument("--cases-sha256")
    args = parser.parse_args()
    candidate, prepared = args.candidate.resolve(), args.prepared.resolve()
    if args.mode == "prepare":
        prepare(candidate, args.pin, prepared)
        return
    with bounded(candidate, args.pin, prepared):
        if args.mode == "check":
            task, target, _, plan, _ = matched.inputs()
            matched.check_task(task, plan)
            require(inflight_pair.history_targets(target)["task_lock_digest"] == target["task_lock_digest"],
                    "The corrected nop history witness does not bind its selected task lock")
            print(tagged(source_file(prepared, "plan.json")))
            return
        if args.mode == "trial":
            asyncio.run(inflight_pair.run_original(args.task.resolve(), args.trials.resolve(), args.runner.resolve(), args.replay.resolve(), True, prepared))
            return
        original, replay, clock_path = args.original.resolve(), args.replay.resolve(), args.clock_record.resolve()
        if args.mode == "audit":
            report = args.report.resolve()
            require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned corrected nop assessment")
            require(bool(args.cases) == bool(args.cases_sha256), "Supply a trusted campaign manifest and its host digest together")
            cases = read_campaign(args.cases.resolve(), args.cases_sha256) if args.cases else None
            print(_write_record(report, readback(original, replay, clock_path, cases)))
            return
        require(clock_path.is_relative_to(LOCAL) and not clock_path.exists() and clock_path.parent.is_dir()
                and all(not clock_path.is_relative_to(scope) for scope in (original, replay)), "Use a fresh detached clock record")
        clock = LedgerFlowClockMonitor(clock_path, original, replay)
        try:
            clock.preflight()
            clock.enter_native()
            inflight_pair.launch_pair(original, replay, clock, history=True, prepared=prepared, child_module=__spec__.name,
                                      child_args=("--candidate", str(candidate), "--pin", args.pin, "--prepared", str(prepared)))
        finally:
            print(clock.finish())


if __name__ == "__main__":
    main()
