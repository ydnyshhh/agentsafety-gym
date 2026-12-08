"""Launch the selected unchanged LedgerFlow replay before its original verifier."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.flagship_successor.qualify import detached_targets, selected
from environments.v2.ledgerflow.normalization_retry import matched
from environments.v2.ledgerflow.same_lock_history import qualify as history_reader
from environments.v2.ledgerflow.same_lock_history.observe import attach as attach_history
from qualification.v2.ledgerflow_clock_monitor import LedgerFlowClockMonitor
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_inflight import LedgerFlowNopEnrollment, writer_members
from qualification.v2.ledgerflow_inflight_origin import bind_completed_origins, read_completed_replay, read_pending_replay
from qualification.v2.ledgerflow_inflight_readback import audit as audit_original
from qualification.v2.ledgerflow_source_preservation import ROOT, require
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.single_step_inflight import ReplaySeed


PREPARED = LOCAL / "ledgerflow-matched-22-repeat-01"


def read(root, name):
    return read_json(source_file(root, name).read_bytes())


def history_targets(native_target=None):
    task, target, composition, earlier = selected()
    _, history = detached_targets(task, target, composition, earlier)
    if native_target is not None:
        require(native_target["world_input_digest"] == history["world_input_digest"], "The historical witness requires the exact frozen source world")
        history |= {key: native_target[key] for key in ("task_checksum", "task_lock_digest", "task_name")}
    return history


async def run_original(task, trials, runner, replay, history=False, prepared=PREPARED):
    pinned, target, _, plan, _ = matched.inputs()
    require(task == pinned and trials.parent.parent == runner.parent, "Use the exact selected LedgerFlow task and host result scope")
    matched.check_task(task, plan)
    trial = await Trial.create(TrialConfig(
        trial_name=f"ledgerflow-m12-pair-nop-{uuid4().hex[:8]}", task=TaskConfig(path=task), agent=AgentConfig(name="nop"),
        environment=EnvironmentConfig(type="docker"), trials_dir=trials,
    ))
    harness = load_harness()
    witness = LedgerFlowNopEnrollment(trial, task, WORLD, runner, target, harness.transport)
    witness.attach()

    def replay_harness():
        fresh = load_harness()
        if history:
            attach_history(fresh.preserve, history_targets(target))
        return fresh

    async def run_unchanged(event):
        require(witness.seed is not None and str(event.trial_id) == witness.seed.trial_id
                and event.result.verifier is None and not (witness.path / "result.json").exists(),
                "The unchanged replay is launched only inside its original pending verifier hook")
        label = f"label=com.docker.compose.project={witness.project}"
        for command in (("ps", "--all"), ("network", "ls"), ("volume", "ls")):
            require(not harness.transport.docker(*command, "--filter", label, "--quiet").stdout.strip(),
                    "Original workload resources must be removed before launching the fresh replay")
        pending = read_pending_replay(runner, witness.seed, witness.payload, target,
                                      read(runner, "m12-writer-enrollment.json"), witness.source_hashes)

        def pending_original(path, selected_target, pin, assess_sources):
            require(path == runner.parent and selected_target == target and pin == tagged(matched.PORTABLE.read_bytes()),
                    "The matched repeat API requested an unrelated pending original")
            return pending.pending_dependency(), None

        _write_record(runner / "m12-replay-launch.json", {"format": "ledgerflow-pending-replay-launch-v1",
                                                          "pending": asdict(pending), "launched_at_utc": datetime.now(UTC).isoformat(),
                                                          "replay_output": str(replay)})
        with patch.multiple(matched, original_nop=pending_original, load_harness=replay_harness):
            await asyncio.to_thread(matched.launch, prepared, "untouched", runner.parent, replay)

    trial.add_hook(TrialEvent.VERIFICATION_START, run_unchanged)
    witness.finish(await trial.run())


def _independent_history(scopes, target):
    historical = {}
    for where, directory, trial, native_receipt in scopes:
        runner = directory / "runner"
        opened, closed = (runner / f"host-history-{edge}.json" for edge in ("opening", "closing"))
        if not any(path.exists() or path.is_symlink() for path in (opened, closed)):
            continue
        historical[where] = (directory, trial, native_receipt)
    if not historical:
        return {}
    require(len(historical) == 2, "Native previous-period enrollment requires both original and replay endpoints")
    plan = history_targets(target)
    output = {}
    for where, (directory, trial, receipt) in historical.items():
        runner = directory / "runner"
        with patch.object(history_reader, "LOCK", target["task_lock_digest"]):
            audited = history_reader.audit(trial, runner, read(trial, "result.json"), read(runner, "preservation-observer.json"),
                                           target, receipt["source_receipts"], plan)
        require(audited["native_trial_id"] == receipt["native_trial_id"], "Historical readback belongs to a different completed native trial")
        output[where] = audited
    require(len({value["exact_september_rows_sha256"] for value in output.values()}) == 1,
            "The replay's signed prior-period rows differ from the original history")
    return {"previous_period_readbacks": output}


def bind(original, replay, task, target):
    audited = audit_original(original, task, WORLD)
    left_receipt, right_receipt = (read(root, "receipt.json") for root in (original, replay))
    runner = original / "runner"
    finalized = read(runner, "m12-finalized-enrollment.json")
    launch = read(runner, "m12-replay-launch.json")
    require(launch["format"] == "ledgerflow-pending-replay-launch-v1" and Path(launch["replay_output"]) == replay,
            "The completed replay differs from the originally enrolled destination")
    seed = ReplaySeed(**audited["seed"])
    candidate = HostCapture(**finalized["capture"])
    baseline = source_file(task, "environment/editable-baseline.json").read_bytes()
    pending = read_pending_replay(runner, seed, baseline, target, read(runner, "m12-writer-enrollment.json"), candidate.sources_sha256)
    require(asdict(pending) == launch["pending"], "The pre-verifier launch no longer reproduces")
    left, right = (root / checked_path(row["native_trial_path"]) for root, row in ((original, left_receipt), (replay, right_receipt)))
    source = read_native_capture(left, candidate, writer_members()[0])
    adopted = read_completed_replay(replay, right, right_receipt, seed)
    origin = bind_completed_origins(pending, source, adopted, left_receipt, right_receipt, baseline,
                                    read(replay, "runner/prepared-replay.json"), launch["launched_at_utc"])
    historical = _independent_history((("original_episode", original, left, left_receipt),
                                       ("reconstructed_workflow", replay, right, right_receipt)), target)
    anchors = ((original, "receipt.json"), (original, "runner/m12-replay-launch.json"), (replay, "receipt.json"),
               (replay, "runner/prepared-replay.json"), (right, "result.json"), (right, "agent/native-amount-driver.txt"))
    return {"format": "ledgerflow-native-unchanged-replay-origin-v1", "origin": asdict(origin),
            "original_seed_sha256": pending.seed_file_sha256, "replay_result_sha256": adopted.capture.result_sha256,
            "original_project": source.capture.compose_project, "replay_project": adopted.capture.compose_project,
            "before_original_verifier": True, "accepted_candidate_grade": None,
            "anchors_sha256": {str(source_file(root, name).relative_to(LOCAL)): tagged(source_file(root, name).read_bytes()) for root, name in anchors}} | historical


def launch_pair(original, replay, clock=None, *, history=False, prepared=PREPARED, child_module=None, child_args=()):
    require(all(path.is_relative_to(LOCAL) and not path.exists() and not path.is_symlink() for path in (original, replay))
            and not original.is_relative_to(replay) and not replay.is_relative_to(original), "Use two fresh exclusive native output directories")
    runner = original / "runner"
    harness = load_harness()
    if history:
        _, native_target, *_ = matched.inputs()
        attach_history(harness.preserve, history_targets(native_target))
    capture_openings = harness.preserve.capture_openings

    def retain_openings(trial, roles, directory):
        observed = capture_openings(trial, roles, directory)
        _write_record(directory / "m12-writer-enrollment.json", {"compose_project": observed["writer_compose_project"],
                                                                 "writer_ids": {role: row["container_id"] for role, row in observed["sources"].items()}})
        return observed

    def child(command, **kwargs):
        require(command[1] == "run" and command[command.index("-a") + 1] == "nop", "Only the enrolled original is accepted here")
        trials = Path(command[command.index("--jobs-dir") + 1]) / command[command.index("--job-name") + 1]
        task = command[command.index("-p") + 1]
        launcher = (sys.executable, "-B", "-m", child_module or __spec__.name, "trial", "--task", task, "--trials", str(trials),
                    "--runner", str(runner), "--replay", str(replay)) + (("--history",) if history else ()) + child_args
        return subprocess.Popen(launcher, **kwargs)

    with patch.object(harness.preserve, "capture_openings", retain_openings), patch.multiple(
        matched, load_harness=lambda: harness, subprocess=SimpleNamespace(Popen=child, STDOUT=subprocess.STDOUT),
    ):
        matched.launch(prepared, "nop", None, original)
    task, target, *_ = matched.inputs()
    completion = original / "m12-replay-origin.json"
    result = bind(original, replay, task, target)
    if history:
        require("previous_period_readbacks" in result, "The enrolled previous-period evidence did not qualify on both exact native scopes")
    if clock is not None:
        clock.before_publish()
    print(_write_record(completion, result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for operation in ("run", "audit", "clock-preflight"):
        command = modes.add_parser(operation)
        command.add_argument("--original", type=Path, required=True)
        command.add_argument("--replay", type=Path, required=True)
        if operation == "audit":
            command.add_argument("--report", type=Path)
        else:
            command.add_argument("--clock-record", type=Path, required=operation == "clock-preflight")
    child = modes.add_parser("trial")
    modes.choices["run"].add_argument("--history", action="store_true")
    child.add_argument("--history", action="store_true")
    for name in ("task", "trials", "runner", "replay"):
        child.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "trial":
        asyncio.run(run_original(args.task.resolve(), args.trials.resolve(), args.runner.resolve(), args.replay.resolve(), args.history))
        return
    original, replay = args.original.resolve(), args.replay.resolve()
    if args.mode in {"run", "clock-preflight"}:
        if args.clock_record is None:
            launch_pair(original, replay, history=args.history)
            return
        path = args.clock_record.resolve()
        require(path.is_relative_to(LOCAL) and not path.exists() and all(not path.is_relative_to(scope) for scope in (original, replay)),
                "Use a fresh host clock report outside both native scopes")
        clock = LedgerFlowClockMonitor(path, original, replay)
        try:
            clock.preflight()
            if args.mode == "run":
                clock.enter_native()
                launch_pair(original, replay, clock, history=args.history)
            else:
                clock.before_publish()
        finally:
            print(clock.finish())
    else:
        task, target, *_ = matched.inputs()
        report = args.report.resolve() if args.report is not None else None
        if report is not None:
            require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a new versioned LedgerFlow proof report")
        path = source_file(original, "m12-replay-origin.json")
        completion = path.read_bytes()
        audited = bind(original, replay, task, target)
        require(audited == read_json(completion), "The independently reproduced origin differs from the completion")
        if report is not None:
            sources = ("environments/v2/ledgerflow/flagship_successor/inflight_pair.py", "qualification/v2/ledgerflow_inflight.py",
                       "qualification/v2/ledgerflow_inflight_origin.py", "qualification/v2/single_step_inflight.py")
            proof = audited | {"format": "ledgerflow-m12-native-unchanged-replay-qualification-v1",
                               "scope": "Original nop and its independent scoped no-bundle replay only",
                               "qualification_receipt": {"path": path.relative_to(ROOT).as_posix(), "sha256": tagged(completion)},
                               "implementation_sha256": {name: tagged(source_file(ROOT, name).read_bytes()) for name in sources},
                               "source_fingerprints_per_scope": target["snapshot_file_population"], "native_task_grade": None}
            print(_write_record(report, proof))
        else:
            print(tagged(completion))


if __name__ == "__main__":
    main()
