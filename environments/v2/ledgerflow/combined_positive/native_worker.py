"""Register source-only observation hooks around a single pinned native Harbor trial."""

import argparse
import asyncio
from importlib.metadata import version
import os
from pathlib import Path
from uuid import UUID

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TrialConfig, TaskConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from environments.v2.ledgerflow.combined_positive.source import ORACLE_SOURCE, measure
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import require


REPLAY_AGENT = "environments.v2.ledgerflow.combined_positive.source:LedgerFlowApprovedSourceWitnessAgent"


async def run(task, jobs, target_path, source_receipts, case):
    require(version("harbor") == "0.28.0", "The positive qualification uses the installed Harbor 0.28.0 lifecycle API")
    target = read(target_path)
    identity = UUID(os.environ["LEDGERFLOW_POSITIVE_TRIAL_ID"])
    agent = AgentConfig(name="oracle") if case == "oracle" else AgentConfig(import_path=REPLAY_AGENT)
    config = TrialConfig(task=TaskConfig(path=task), agent=agent, environment=EnvironmentConfig(type="docker"), trials_dir=jobs)
    trial = await Trial.create(config, trial_id=identity)

    async def snapshot(event):
        require(event.task_name == target["task_name"] and str(event.trial_id) == str(identity), "Harbor dispatched an unrelated native event")
        before = event.event is TrialEvent.AGENT_START
        expected = target["baseline_application_files_sha256"] if before else target["approved_application_files_sha256"]
        boundary = "before-work" if before else "after-work"
        await measure(trial.agent_environment, ORACLE_SOURCE, expected, source_receipts / f"source-{boundary}.json", str(identity), boundary)

    if case == "oracle":
        trial.add_hook(TrialEvent.AGENT_START, snapshot)
        trial.add_hook(TrialEvent.AGENT_END, snapshot)
    result = await trial.run()
    require(result.exception_info is None, "Native Harbor positive workload reported an exception")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("task", "jobs", "targets", "source-receipts"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--case", choices=("oracle", "repaired"), required=True)
    args = parser.parse_args()
    asyncio.run(run(args.task.resolve(), args.jobs.resolve(), args.targets.resolve(), args.source_receipts.resolve(), args.case))
