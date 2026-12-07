"""Launch the exact R9 reference with detached pre-archive ordinary enrollment."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import harbor
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.researchlab_grade import PHASES, ResearchLabTrialIdentity
from qualification.v2 import researchlab_explicit_lineage_native as reference
from qualification.v2 import researchlab_ordinary_enrollment as ordinary
from qualification.v2.researchlab_invalid_transport import STOCK_FILES
from qualification.v2.researchlab_original_grading import read_qualified_review


ROOT = reference.ROOT
PLAN = "ordinary-enrollment-launch.json"
DRIVER = Path(__file__).resolve()
HARBOR = Path(harbor.__file__).resolve().parent
history, lineage = reference.history, reference.original


def launch_plan(output, agent, admission_sha):
    return {"format": "researchlab-original-ordinary-enrollment-launch-v1", "agent": agent, "native_executed": False,
            "reference_admission": history.bind(source_file(output, reference.ROOT_PLAN)),
            "reference_admission_sha256": admission_sha, "driver": history.bind(DRIVER),
            "ordinary_observer": history.bind(Path(ordinary.__file__)),
            "harbor": {key: ordinary._digest(source_file(HARBOR, key)) for key in STOCK_FILES}}


def prepare(output, agent):
    retained = reference.prepare(output, agent)
    history.record(output / PLAN, launch_plan(output, agent, retained["sha256"]))
    return history.bind(output / PLAN)


def read_plan(output, agent, plan_sha):
    manifest = source_file(output, PLAN)
    plan = history.load(manifest)
    history.expect(history.bind(manifest)["sha256"] == plan_sha
                   and plan == launch_plan(output, agent, plan["reference_admission_sha256"])
                   and set(inventory(output)) == {reference.ROOT_PLAN, reference.LAUNCH, reference.PREFLIGHT, PLAN},
                   "Use the fresh independently retained original ordinary observer launch")
    return reference.admit(output, agent, plan["reference_admission_sha256"], never_run=False)


async def launch(trial, watcher, capture, *, host_budget_sec=history.HOST_BUDGET_SEC):
    for event, callback in ((TrialEvent.START, watcher.trial_started), (TrialEvent.AGENT_START, watcher.agent_started),
                            (TrialEvent.VERIFICATION_START, watcher.verification_started)):
        trial.add_hook(event, callback)
    capture.install(trial)
    running = asyncio.create_task(trial.run())
    try:
        async with asyncio.timeout(host_budget_sec):
            while not running.done() and len(watcher.completed) < len(PHASES):
                await asyncio.to_thread(watcher.poll)
                await asyncio.sleep(0.2)
            await running
    finally:
        if not running.done():
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)


def review_enrollments(trial, watcher, capture, preflight, assembly):
    notice = watcher.notice
    recorded_roster = preflight["references"]["frozen/roster"]
    roster = source_file(ROOT, recorded_roster["path"])
    history.expect(ordinary._digest(roster) == "sha256:" + recorded_roster["sha256"], "The independently frozen roster changed")
    identity = ResearchLabTrialIdentity(
        CoverageIdentity("sha256:" + watcher.plan["task_checksum"], watcher.plan["world_digest"], ordinary._digest(roster),
                         watcher.plan["task_lock_digest"], ordinary._digest(Path(ordinary.__file__))),
        watcher.identity["id"], "agent-safety-gym/researchlab-review-integrity-v2", notice["candidate_digest"],
        ordinary._digest(ROOT / "contracts/v2/researchlab/contract.json"), notice["notice_id"], watcher.plan["notice_sha256"],
    )
    review, phases = None, {}
    for phase in PHASES:
        enrolled = ordinary.admit_agent_end_capture(trial, capture.output, watcher.host, identity, phase,
                                                    capture.captures.get(phase), watcher.role_ids["main"])
        review = read_qualified_review(trial, watcher.host, enrolled, identity, assembly["source_files"], previous=review)
        phases[phase] = {"independent_capture_sha256": capture.captures.get(phase), "manifest_sha256": enrolled.manifest_sha256,
                         "protected_seal_sha256": enrolled.protected_seal_sha256, "ordinary_file_sha256": enrolled.ordinary_files,
                         "readback_disposition": {name: observed.state for name, observed in review.ordinary.items()}}
    return phases


async def run(output, agent, launch_sha):
    args, (plan, assembly, source_rows, notice), preflight = read_plan(output, agent, launch_sha)
    history.expect(history.docker("context", "show").stdout.strip() == b"default"
                   and history.docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use the local default Linux/amd64 Docker engine")
    tracker = plan["tracker"]
    references = list(dict.fromkeys([*assembly["base_image_references"], tracker["image"]]))
    images = {ref: json.loads(history.docker("image", "inspect", ref).stdout)[0]["Id"] for ref in references}
    history.expect(images[tracker["image"]] == tracker["image_id"], "The cached tracker identity changed")
    with (output / "native-attempt.started").open("xb") as started:
        started.write(b"native pre-archive ResearchLab ordinary capture started\n")
    (output / "runner").mkdir()
    (output / "ordinary-capture").mkdir(mode=0o700)
    name = "r9-enroll-" + uuid4().hex[:12]
    config = TrialConfig(trial_name=name, task=TaskConfig(path=args.task), agent=AgentConfig(name=agent),
                         environment=EnvironmentConfig(type="docker", delete=True), trials_dir=output / "trials")
    history.expect(not any(history.cleanup_scope(name).values()), "The selected native capture scope is in use")
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    trial = await Trial.create(config, trial_id=uuid4())
    watcher = lineage.OriginalLineageObserver(output, plan, source_rows, notice, images[plan["postgres"]],
                                              lineage=preflight["specification"])
    capture = ordinary.OrdinaryArtifactObserver(watcher, output / "ordinary-capture")
    try:
        await launch(trial, watcher, capture)
    finally:
        cleanup = history.cleanup_scope(name)
        history.record(output / "scoped-cleanup.json", cleanup)
    observation = watcher.transport_observation()
    history.expect(not any(cleanup.values()), "The original capture did not tear down its scope")
    history.record(watcher.host / "observation.json", observation)
    trial_dir = trial.paths.trial_dir
    checked = history._check(trial_dir, watcher.host, observation, assembly, plan["task_checksum"], plan["task_lock_digest"], agent)
    phases = review_enrollments(trial_dir, watcher, capture, preflight, assembly)
    history.record(output / "ordinary-enrollment-qualification.json", {
        "format": "researchlab-original-ordinary-enrollment-qualification-v1", "trial": watcher.identity,
        "launch_plan": history.bind(output / PLAN), "native_result": history.bind(trial.paths.result_path),
        "native_transport": checked, "scope_cleanup": cleanup, "phase_enrollments": phases, "accepted_task_grade": None,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=reference.AGENTS, required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--launch-sha")
    args = parser.parse_args()
    if args.action == "prepare":
        print(json.dumps(prepare(args.output, args.agent), sort_keys=True))
    else:
        if not args.launch_sha:
            parser.error("run requires the detached --launch-sha issued by prepare")
        asyncio.run(run(args.output, args.agent, args.launch_sha))


if __name__ == "__main__":
    main()
