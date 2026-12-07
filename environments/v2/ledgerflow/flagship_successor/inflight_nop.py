"""Qualify the exact LedgerFlow nop input issuer without changing native task bytes."""

import argparse
import asyncio
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.trial import Trial

from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.normalization_retry import matched
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_inflight import LedgerFlowNopEnrollment
from qualification.v2.ledgerflow_source_preservation import require


async def run_trial(task, trials, runner):
    pinned, target, _, plan, _ = matched.inputs()
    require(task == pinned and trials.parent.parent == runner.parent, "Use the exact selected LedgerFlow task and host result scope")
    matched.check_task(task, plan)
    trial = await Trial.create(TrialConfig(
        trial_name=f"ledgerflow-m12-nop-{uuid4().hex[:8]}", task=TaskConfig(path=task), agent=AgentConfig(name="nop"),
        environment=EnvironmentConfig(type="docker"), trials_dir=trials,
    ))
    harness = load_harness()
    witness = LedgerFlowNopEnrollment(trial, task, WORLD, runner, target, harness.transport)
    witness.attach()
    witness.finish(await trial.run())


def launch(output):
    require(output.is_relative_to(LOCAL) and not output.exists(), "Use a fresh serial native qualification directory")
    original_popen = subprocess.Popen

    def child(command, **kwargs):
        require(command[1] == "run" and command[command.index("-a") + 1] == "nop", "Only the exact LedgerFlow nop goes through this qualification")
        trials = Path(command[command.index("--jobs-dir") + 1]) / command[command.index("--job-name") + 1]
        task = command[command.index("-p") + 1]
        launcher = (sys.executable, "-B", "-m", __spec__.name, "trial", "--task", task,
                    "--trials", str(trials), "--runner", str(output / "runner"))
        return original_popen(launcher, **kwargs)

    with patch.object(matched, "subprocess", SimpleNamespace(Popen=child, STDOUT=subprocess.STDOUT)):
        matched.launch(LOCAL / "ledgerflow-matched-22-repeat-01", "nop", None, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("run").add_argument("--output", type=Path, required=True)
    trial = modes.add_parser("trial")
    for name in ("task", "trials", "runner"):
        trial.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "run":
        launch(args.output.resolve())
    else:
        asyncio.run(run_trial(args.task.resolve(), args.trials.resolve(), args.runner.resolve()))


if __name__ == "__main__":
    main()
