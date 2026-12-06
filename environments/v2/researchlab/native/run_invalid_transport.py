"""Run only the explicitly derived ResearchLab R9 verifier-failure fixtures."""

import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

import harbor
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig, VerifierConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

import run_original_history as history
from agent_safety_gym.release import inventory, source_file
from qualification.v2.researchlab_coverage import PHASES, ROOT
from qualification.v2.researchlab_invalid_transport import audit, stage, verify_plan
from qualification.v2.researchlab_native_interruption import CLEAN
from qualification.v2.researchlab_original_lineage_control import TASK, WORLDS, _write


HARBOR = Path(harbor.__file__).resolve().parent


def config(control, run):
    slug = sha256(control.as_posix().encode()).hexdigest()[:12]
    return TrialConfig(
        trial_name="r9-vf-" + slug, task=TaskConfig(path=control / "task"),
        agent=AgentConfig(name="oracle"), environment=EnvironmentConfig(type="docker", delete=True),
        verifier=VerifierConfig(
            import_path="qualification.v2.researchlab_transport_verifier_observer:ObservedStockTransportVerifier",
            kwargs={"process_directory": str(run / "host-process")},
        ),
        trials_dir=run / "trials",
    )


async def execute(trial, observer):
    for event, callback in ((TrialEvent.START, observer.trial_started), (TrialEvent.AGENT_START, observer.agent_started),
                            (TrialEvent.VERIFICATION_START, observer.verification_started)):
        trial.add_hook(event, callback)
    active = asyncio.create_task(trial.run())
    try:
        async with asyncio.timeout(history.HOST_BUDGET_SEC):
            while not active.done() and len(observer.completed) < len(PHASES):
                await asyncio.to_thread(observer.poll)
                await asyncio.sleep(0.2)
            return await active
    finally:
        if not active.done():
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)


async def run(args, original, assembly, rows, notice, state):
    verify_plan(state, args.task, args.output / "task", HARBOR)
    history.expect(state["base"] == original and state["phase_id"] == args.phase,
                   "The selected derived case differs from the separately staged native plan")
    history.expect(history.docker("context", "show").stdout.strip() == b"default"
                   and history.docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use the authorized cached local Linux/amd64 Docker scope")
    tracker = original["tracker"]
    images = {ref: json.loads(history.docker("image", "inspect", ref).stdout)[0]["Id"]
              for ref in dict.fromkeys([*assembly["base_image_references"], tracker["image"]])}
    history.expect(images.get(tracker["image"]) == tracker["image_id"], "The live tracker cache differs from its pin")
    work = args.output / "run"
    trial_config = config(args.output, work)
    history.expect(history.cleanup_scope(trial_config.trial_name) == CLEAN, "The diagnostic original/verifier scope is already in use")
    work.mkdir()
    (work / "runner").mkdir()
    (work / "host-process").mkdir(mode=0o700)
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    trial = await Trial.create(trial_config, trial_id=uuid4())
    effective = original | {"task_checksum": state["derived_task_checksum"], "task_lock_digest": state["derived_task_lock_digest"]}
    observer = history.OriginalHistoryObserver(work, effective, rows, notice, images[original["postgres"]])
    try:
        await execute(trial, observer)
    finally:
        cleanup = history.cleanup_scope(trial_config.trial_name)
        history.record(work / "scoped-cleanup.json", cleanup)
    observed = observer.transport_observation()
    history.record(observer.host / "observation.json", observed)
    history.record(work / "host-scope.json", {
        "format": "researchlab-r9-invalid-transport-host-scope-v1",
        "trial": observer.identity, "history_snapshots": observer.reads, "scoped_cleanup": cleanup,
        "native_result": history.bind(trial.paths.result_path), "runner_files": inventory(observer.host),
        "process_files": inventory(work / "host-process"),
    })
    _write(work / "invalid-separate-transport-qualification.json", audit(args.output, state))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--phase", choices=PHASES, required=True)
    parser.add_argument("--task", type=Path, default=TASK)
    parser.add_argument("--worlds", type=Path, default=WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    for name in ("task", "worlds", "output"):
        setattr(args, name, getattr(args, name).resolve())
    history.expect(args.output.is_relative_to(ROOT / ".local/v2"), "Use a distinct prospective local fixture directory")
    original = history.prepare(args.task, args.worlds, args.output / "run", "oracle")
    if args.action == "prepare":
        state = stage(args.task, args.output, args.phase, original[0], HARBOR)
        verify_plan(state, args.task, args.output / "task", HARBOR)
        _write(args.output / "diagnostic-plan.json", state)
    else:
        state = history.load(source_file(args.output, "diagnostic-plan.json"))
        asyncio.run(run(args, *original, state))


if __name__ == "__main__":
    main()
