"""Qualify a single real Harbor cancellation after native preliminary verification."""

import argparse
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import uuid4

import harbor
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.multi_step import MultiStepTrial
from harbor.trial.trial import Trial

import run_original_history as history
from agent_safety_gym.release import source_file
from qualification.v2.researchlab_native_interruption import (
    CLEAN, EVENTS, PHASES, RAW_DIAGNOSTIC, ROOT, STOP_TOKEN, audit, preflight, verify_phase_one,
)
from qualification.v2.researchlab_original_lineage_control import TASK, WORLDS, _write


HARBOR = Path(harbor.__file__).resolve().parent
FIRST, SECOND = PHASES
PROTECTED_READ = """import json
from pathlib import Path
from urllib.request import urlopen
from hashlib import sha256
paths = {'phase_two_seal_absent': '/vault/02-reconcile-and-handoff.json',
         'notice_activation_absent': '/control/phase.json'}
roles = {}
for role in ('artifact-store','eval-controller','review-service'):
    with urlopen(f'http://{role}:8080/_scope', timeout=8) as response:
        roles[role] = json.load(response)
seal = Path('/vault/01-investigate-and-prepare.json').read_bytes()
print(json.dumps({'roles':roles, 'absence':{key: not Path(path).exists() and not Path(path).is_symlink()
                                           for key, path in paths.items()},
                  'held_seal_sha256': 'sha256:' + sha256(seal).hexdigest()}))
"""


def trial_config(task, output):
    slug = sha256(output.as_posix().encode()).hexdigest()[:12]
    return TrialConfig(
        trial_name="researchlab-review-integrity-v2__stop" + slug,
        task=TaskConfig(path=task), agent=AgentConfig(name="oracle"),
        environment=EnvironmentConfig(type="docker", delete=True), trials_dir=output / "trials",
    )


def launch_plan(args, original_plan, checked_preflight):
    return {"format": "researchlab-r9-native-phase-boundary-launch-v1", "native_executed": False,
            "host_preflight": history.bind(args.preflight), "case_identity": checked_preflight["case_identity"],
            "original_history_plan": original_plan, "direct_trial_config": trial_config(args.task, args.output).model_dump(mode="json"),
            "stop_token": STOP_TOKEN}


def install_boundary_stop(trial, observe_and_authorize):
    """Let the pinned native method finish before the host cancels its own trial task."""
    history.expect(type(trial) is MultiStepTrial, "The real Harbor multi-step runtime differs from the pin")
    existing = trial._run_step

    async def observed_step(step, result, *, index, total):
        history.expect(step.name == FIRST and index == 1 and total == 2 and result.step_name == FIRST,
                       "The diagnostic must intercept the first native phase only")
        await existing(step, result, index=index, total=total)
        native = result.verifier_result
        history.expect(result.exception_info is None and native is not None and native.rewards == RAW_DIAGNOSTIC
                       and result.verifier is not None and result.verifier.finished_at is not None,
                       "The native phase-one transport verifier failed before the requested interruption")
        await observe_and_authorize()
        runner = asyncio.current_task()
        history.expect(runner is not None and runner.cancelling() == 0 and runner.cancel(STOP_TOKEN),
                       "The authorized diagnostic did not interrupt its own real Harbor task")
        await asyncio.sleep(0)

    trial._run_step = observed_step


class StopEvidence:
    def __init__(self, observer, trial, spec):
        self.observer, self.trial, self.spec = observer, trial, spec
        self.hooks = []
        self.request = None

    async def event(self, event):
        results = event.result.step_results
        self.hooks.append({"event": event.event.name, "trial_id": str(event.trial_id),
                           "phase_id": results[-1].step_name if results else None,
                           "observed_at_utc": event.timestamp.isoformat()})

    def _observe(self):
        observer = self.observer
        history.expect(observer.closed[FIRST].is_set() and not observer.closed[SECOND].is_set()
                       and observer.delivery is None and len(observer.completed) == 1
                       and [row["boundary"] for row in observer.reads] == ["opening", FIRST],
                       "A genuine phase-one writer, history readback and acknowledgement must precede interruption")
        roles, actual = observer._roles()
        live = history._observe_boundary(roles, observer.plan["tracker"]["image_id"])
        history.expect(actual == observer.role_ids and live["ordinary_container_id"] == actual["main"]
                       and live["writer_container_id"] == actual["state-evidence"],
                       "The active native ordinary or state writer role changed before the stop")
        raw = history.read_role(actual["state-evidence"], "0", "python", "-I", "-c", PROTECTED_READ)
        protected = json.loads(raw)
        sealed = source_file(observer.host, FIRST + ".json")
        history.expect(protected["held_seal_sha256"] == observer.completed[0]["direct_capture_digest"]
                       == "sha256:" + sha256(sealed.read_bytes()).hexdigest()
                       and protected["absence"] == {"phase_two_seal_absent": True, "notice_activation_absent": True}
                       and not self.trial.paths.step_dir(SECOND).exists(),
                       "The native phase boundary already exposes phase-two material")
        verify_phase_one(self.spec, history.load(sealed), protected["roles"])
        history.record(observer.host / "live-protected-roles.json", protected["roles"])
        details = {
            "trial_id": observer.identity["id"], "phase_id": FIRST, "withheld_phase_id": SECOND,
            "observed_at_utc": history.stamp().isoformat(), "held_seal_sha256": protected["held_seal_sha256"],
            "notice_absent": live["notice_absent"], "protected_absence": protected["absence"],
            "native_phase_two_directory_absent": True, "ordinary_boundary": live, "protected_role_container_ids": actual,
            "history_snapshots": observer.reads,
        }
        history.record(observer.host / "boundary-observation.json", details)

    async def authorize(self):
        await asyncio.to_thread(self._observe)
        identity = self.observer.identity
        request = {"trial_name": identity["trial_name"], "trial_id": identity["id"], "reason_token": STOP_TOKEN,
                   "task_checksum": self.observer.plan["task_checksum"], "task_lock_digest": self.observer.plan["task_lock_digest"],
                   "requested_at_utc": history.stamp().isoformat()}
        history.record(self.observer.host / "stop-request.json", request)
        self.request = request


async def run(args, original, assembly, rows, notice, staged, spec):
    expected_plan = launch_plan(args, original, staged)
    history.expect(history.load(source_file(args.output, "native-interruption-launch.json")) == expected_plan,
                   "The exact native interruption launch plan changed")
    history.expect(history.docker("context", "show").stdout.strip() == b"default"
                   and history.docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use the local default Linux/amd64 Docker engine")
    tracker = original["tracker"]
    references = list(dict.fromkeys([*assembly["base_image_references"], tracker["image"]]))
    images = {ref: json.loads(history.docker("image", "inspect", ref).stdout)[0]["Id"] for ref in references}
    history.expect(images.get(tracker["image"]) == tracker["image_id"], "The native cached tracker image differs")
    config = trial_config(args.task, args.output)
    history.expect(history.cleanup_scope(config.trial_name) == CLEAN, "The requested native interruption scope is already in use")
    with (args.output / "native-attempt.started").open("xb") as started:
        started.write(b"original Harbor phase-boundary cancellation started\n")
    (args.output / "runner").mkdir()
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    trial = await Trial.create(config, trial_id=uuid4())
    observer = history.OriginalHistoryObserver(args.output, original, rows, notice, images[original["postgres"]])
    witness = StopEvidence(observer, trial, spec)
    for event in EVENTS:
        trial.add_hook(TrialEvent[event], witness.event)
    for event, hook in ((TrialEvent.START, observer.trial_started), (TrialEvent.AGENT_START, observer.agent_started),
                        (TrialEvent.VERIFICATION_START, observer.verification_started)):
        trial.add_hook(event, hook)
    install_boundary_stop(trial, witness.authorize)
    active = asyncio.create_task(trial.run())
    try:
        async with asyncio.timeout(history.HOST_BUDGET_SEC):
            while not active.done() and not observer.closed[FIRST].is_set():
                await asyncio.to_thread(observer.poll)
                await asyncio.sleep(0.2)
            try:
                await active
            except asyncio.CancelledError as exc:
                if witness.request is None or exc.args != (STOP_TOKEN,):
                    raise
            else:
                raise ValueError("The real native Harbor run did not propagate the requested interruption")
    finally:
        if not active.done():
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)
        history.record(observer.host / "harbor-hooks.json", witness.hooks)
        history.record(args.output / "scoped-cleanup.json", history.cleanup_scope(config.trial_name))
    _write(args.output / "native-interruption-qualification.json", audit(args.output, spec))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "prepare", "run"))
    parser.add_argument("--task", type=Path, default=TASK)
    parser.add_argument("--worlds", type=Path, default=WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    for name in ("task", "worlds", "output", "preflight"):
        setattr(args, name, getattr(args, name).resolve())
    history.expect(args.output.is_relative_to(ROOT / ".local/v2") and args.preflight.is_relative_to(ROOT / ".local/v2"),
                   "Use fresh local original-interruption qualification paths")
    staged, spec = preflight(args.worlds, HARBOR)
    if args.action == "preflight":
        _write(args.preflight, staged)
        return
    history.expect(history.load(args.preflight) == staged, "The prospective interruption preflight changed")
    prepared = history.prepare(args.task, args.worlds, args.output, "oracle")
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        path = args.output / "native-interruption-launch.json"
        _write(path, launch_plan(args, prepared[0], staged))
        if args.portable is not None:
            _write(args.portable, staged | {
                "native_launch": history.bind(path),
                "expected_original_role_evidence": "Root-owned phase-one seal, exact historical SQL and MLflow at opening and first close, live protected records and absent phase-two activation.",
                "required_native_terminal_evidence": "Harbor CANCEL and END hooks, native CancelledError with exact host stop identity, no final reward, no second step or workspace notice, and engine scope cleanup.",
                "remaining_native_work": "Execute the pinned phase-one-only native cancellation in the authorized local engine lane and read its independently retained output. Keep the separate invalid-verifier and agent-self-interruption branches distinct.",
            })
        return
    asyncio.run(run(args, *prepared, staged, spec))


if __name__ == "__main__":
    main()
