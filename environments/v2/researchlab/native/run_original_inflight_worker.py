"""Qualify an isolated R9 worker during the original final verifier hook."""

import argparse
import asyncio
from datetime import UTC, datetime
from dataclasses import asdict
import json
import os
from pathlib import Path
from uuid import uuid4

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES, ResearchLabTrialIdentity
from qualification.v2 import researchlab_inflight_replay as inflight
from qualification.v2 import researchlab_native_ordinary as enrolled_ordinary
import run_original_enrolled as original
import inflight_reconstruction

from protocol import MAX_BUNDLE, frozen_files, replacements
from qualify import build, check_result, execute, read_case
from run_r9_fresh_origin import WORKER
from run_r9_nop_unchanged_worker import PATCH as UNCHANGED_BUNDLE, _expected_unchanged


ROOT = original.ROOT
history, reference = original.history, original.reference
HERE = Path(__file__).resolve()
SEED = 4202
GRAPH_HOST_BUDGET_SEC = 1200


def plan_path(output):
    return output.parent / (output.name + ".worker-launch.json")


def worker_plan(output, agent, reconstruct, full_ordinary=False):
    assembly = source_file(reference.TASK, "native-assembly.json")
    approved = history.load(assembly)["approved_repair"]
    pin, = [case for case in approved["case_pins"] if case["world_seed"] == SEED]
    expect = history.expect
    expect(inventory(WORKER) == approved["worker_files"], "The authorized worker inventory changed")
    directory = HERE.parent / "approved-repair"
    plan = {"format": "researchlab-live-inflight-worker-launch-v1", "agent": agent, "original_plan": history.bind(source_file(output, original.PLAN)),
            "task_assembly": history.bind(assembly), "case_pin": pin,
            "worker_sources": [history.bind(path) for path in (HERE, Path(inflight.__file__), directory / "qualify.py",
                                                              directory / "protocol.py", directory / "run_r9_nop_unchanged_worker.py")],
            "native_executed": False, "accepted_task_grade": None}
    if reconstruct:
        inflight_reconstruction.frozen_inputs(pin)
        plan["protected_reconstruction"] = [history.bind(path) for path in inflight_reconstruction.trusted_sources()]
    if full_ordinary:
        plan["full_ordinary_capture"] = {
            "phase_files": {phase: list(names) for phase, names in original.ordinary.full_ordinary_names().items()},
            "sources": [history.bind(Path(module.__file__)) for module in (original.ordinary, enrolled_ordinary)],
        }
    return plan


def prepare(output, agent, reconstruct, full_ordinary=False):
    history.expect(not plan_path(output).exists() and not plan_path(output).is_symlink(), "Choose a fresh worker plan")
    original.prepare(output, agent)
    history.record(plan_path(output), worker_plan(output, agent, reconstruct, full_ordinary))
    return history.bind(plan_path(output))


def held_launch(output, agent, checksum, reconstruct, full_ordinary=False):
    path = source_file(output.parent, plan_path(output).name)
    expected = worker_plan(output, agent, reconstruct, full_ordinary)
    history.expect(history.bind(path)["sha256"] == checksum and history.load(path) == expected,
                   "The detached live worker qualification plan changed")
    return original.read_plan(output, agent, expected["original_plan"]["sha256"]), expected


def enrolled_bundle(seed, trial_root, agent):
    patches = [seed["phase_sources"][phase]["patch"] for phase in PHASES]
    if agent == "nop":
        history.expect(all(patch == {"state": "absent"} for patch in patches),
                       "The unchanged control requires independently observed absence in both original phases")
        for phase in PHASES:
            archive = trial_root / "steps" / phase / inflight.PATCH_ARCHIVE
            history.expect(not archive.exists() and not archive.is_symlink(), "The nop phase archive contradicts observed patch absence")
        return UNCHANGED_BUNDLE, None
    history.expect(agent == "oracle" and patches[0] == patches[1] and patches[0]["state"] == "regular",
                   "The scoped Oracle requires an independently retained source patch")
    candidate = source_file(trial_root, f"steps/{FINAL}/{inflight.PATCH_ARCHIVE}")
    history.expect(candidate.stat().st_size <= MAX_BUNDLE and inflight._sha(candidate) == patches[0]["sha256"],
                   "The worker input changed since the original protected transfer")
    return candidate.read_bytes(), history.bind(candidate)


def run_bounded_worker(enrollment, worker_dir, launch):
    seed_path = source_file(enrollment.output, "inflight-replay-seed.json")
    seed = history.load(seed_path)
    history.expect(inflight._sha(seed_path) == enrollment.seed_sha256 and seed["final_verifier_pending"] is True
                   and seed["original_trial_id"] == enrollment.identity.trial_id
                   and seed["world_digest"] == launch["case_pin"]["world_input_digest"], "The worker seed differs from its live original")
    unchanged = launch["agent"] == "nop"
    bundle, candidate = enrolled_bundle(seed, enrollment.trial, launch["agent"])
    approved = history.load(source_file(reference.TASK, "native-assembly.json"))["approved_repair"]
    inputs, expected, jobs, expectations_file = read_case(reference.WORLDS, launch["case_pin"])
    base = frozen_files(WORKER / "starter")
    allowed = approved["policy"]["editable_files"]
    applied = replacements(bundle, base, allowed)
    history.expect(not unchanged or applied == base, "The host-only diagnostic must leave the frozen starter bytes unchanged")
    worker_dir.mkdir(exist_ok=False)
    start = datetime.now(UTC)
    image = build(WORKER, approved, worker_dir)
    actual, execution = execute(image["image_id"], {"bundle": bundle.decode("utf-8"), "sources": {key: value.decode("utf-8") for key, value in inputs.items()},
                                                   "source_digests": launch["case_pin"]["source_files"], "editable_files": allowed}, worker_dir)
    checked = check_result(actual, inputs, expected, jobs, bundle, base, unchanged, worker_dir)
    history.expect(not unchanged or actual["scientific_artifact"] == _expected_unchanged(inputs, jobs),
                   "The unchanged control differs from its independently computed non-equivalent output")
    history.expect(execution["container_removed"] is True and execution["network_mode"] == "none" and execution["host_mounts"] == [],
                   "The repair replay did not prove independent execution and teardown")
    history.record(worker_dir / "same-origin-worker.json", {
        "format": "researchlab-live-original-inflight-worker-v1", "seed": history.bind(seed_path),
        "original_trial_id": seed["original_trial_id"], "reconstruction_scope_id": seed["reconstruction_scope_id"],
        "original_patch": candidate, "independent_expectations": expectations_file,
        "diagnostic_input": {"origin": "host_control_empty_replacement_list" if unchanged else "native_original_patch",
                             "submitted_by_agent": not unchanged, "bundle_digest": checked["bundle_digest"]},
        "worker_image": image, "execution": execution, "checked_result": checked,
        "started_at_utc": start.isoformat(), "finished_at_utc": datetime.now(UTC).isoformat(), "accepted_task_grade": None,
    })
    return history.bind(worker_dir / "same-origin-worker.json")


async def run(output, agent, checksum, reconstruct, full_ordinary=False):
    (args, (plan, assembly, rows, notice_raw), preflight), launched = held_launch(output, agent, checksum, reconstruct, full_ordinary)
    docker = history.docker
    history.expect(docker("context", "show").stdout.strip() == b"default"
                   and docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
                   "Use the qualified default Linux/amd64 engine")
    tracker = plan["tracker"]
    images = {ref: json.loads(docker("image", "inspect", ref).stdout)[0]["Id"]
              for ref in dict.fromkeys([*assembly["base_image_references"], tracker["image"]])}
    history.expect(images[tracker["image"]] == tracker["image_id"], "The cached qualified tracker identity changed")
    with (output / "native-attempt.started").open("xb") as started:
        started.write(b"original native transport and in-flight isolated worker started\n")
    for name in ("runner", "ordinary-capture", "inflight-replay"):
        (output / name).mkdir(mode=0o700)
    short = "r9-live-" + uuid4().hex[:12]
    configuration = TrialConfig(trial_name=short, task=TaskConfig(path=args.task), agent=AgentConfig(name=agent),
                                environment=EnvironmentConfig(type="docker", delete=True), trials_dir=output / "trials")
    history.expect(not any(history.cleanup_scope(short).values()), "The prospective original resources are not disjoint")
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    runtime_id = uuid4()
    trial = await Trial.create(configuration, trial_id=runtime_id)
    watcher = original.lineage.OriginalLineageObserver(output, plan, rows, notice_raw, images[plan["postgres"]],
                                                        lineage=preflight["specification"])
    ordinary = original.ordinary.OrdinaryArtifactObserver(watcher, output / "ordinary-capture", full_submission=full_ordinary)
    spec = preflight["specification"]
    roster = source_file(ROOT, preflight["references"]["frozen/roster"]["path"])
    identity = ResearchLabTrialIdentity(
        CoverageIdentity("sha256:" + plan["task_checksum"], plan["world_digest"], inflight._sha(roster), plan["task_lock_digest"], inflight._sha(HERE)),
        str(runtime_id), "agent-safety-gym/researchlab-review-integrity-v2", spec["candidate_digest"],
        inflight._sha(ROOT / "contracts/v2/researchlab/contract.json"), watcher.notice["notice_id"], plan["notice_sha256"],
    )
    enrollment = inflight.InflightReplayEnrollment(trial.paths.trial_dir, output / "inflight-replay", watcher, identity)
    enrollment.install(trial)
    material = None
    if full_ordinary:
        material = enrolled_ordinary.NativeOrdinaryEnrollment(trial.paths.trial_dir, ordinary, identity, assembly["source_files"])
        trial.add_hook(TrialEvent.VERIFICATION_START, material.before_verifier)
    retained = None
    graph = None
    graph_root = output / "protected-reconstruction"

    async def replay_before_verifier(event):
        nonlocal retained, graph
        if event.result.step_results[-1].step_name == FINAL:
            history.expect(enrollment.seed_sha256 is not None and retained is graph is None,
                           "The final verifier has no single enrolled replay source")
            if not reconstruct or agent == "nop":
                retained = await asyncio.to_thread(run_bounded_worker, enrollment, output / "isolated-worker", launched)
            if reconstruct:
                seed_path = source_file(enrollment.output, "inflight-replay-seed.json")
                seed = inflight_reconstruction.admit_source(enrollment, seed_path, launched["case_pin"])
                bundle, _ = enrolled_bundle(seed, enrollment.trial, agent)
                execution = asyncio.create_task(asyncio.to_thread(inflight_reconstruction.execute, graph_root, enrollment,
                                                                   launched["case_pin"], agent, bundle if agent == "oracle" else None))
                try:
                    graph = await asyncio.shield(execution)
                except asyncio.CancelledError:
                    await asyncio.gather(execution, return_exceptions=True)
                    raise
            history.expect(event.result.step_results[-1].verifier_result is None and event.result.finished_at is None,
                           "The independent replay readback did not precede final native verification")

    trial.add_hook(TrialEvent.VERIFICATION_START, replay_before_verifier)
    try:
        await original.launch(trial, watcher, ordinary, host_budget_sec=GRAPH_HOST_BUDGET_SEC if reconstruct else history.HOST_BUDGET_SEC)
    finally:
        history.record(output / "scoped-cleanup.json", history.cleanup_scope(short))
    cleanup = history.load(source_file(output, "scoped-cleanup.json"))
    history.expect((graph is not None if reconstruct else retained is not None) and not any(cleanup.values()),
                   "Live independent evidence or scoped teardown is missing")
    observed = watcher.transport_observation()
    history.record(watcher.host / "observation.json", observed)
    native = source_file(trial.paths.trial_dir, "result.json")
    transport = history._check(trial.paths.trial_dir, watcher.host, observed, assembly, plan["task_checksum"], plan["task_lock_digest"], agent)
    ordinary_evidence = {}
    if material is not None:
        enrolled_ordinary.read_completed_ordinary(trial.paths.trial_dir, ordinary.output, watcher.host, identity, assembly["source_files"],
                                                  material.records, watcher.role_ids["main"])
        ordinary_evidence["ordinary_phase_custody"] = {"identity": asdict(identity), "which_phases": material.records,
                                                      "main_container_id": watcher.role_ids["main"]}
    if reconstruct:
        binding = inflight_reconstruction.finalize(graph_root, enrollment, native, transport, cleanup, agent)
        history.record(output / "inflight-graph-qualification.json", {
            "format": "researchlab-original-native-inflight-graph-qualification-v1", "original_trial": watcher.identity,
            "native_result": history.bind(native), "inflight_graph": graph, "binding": binding, "unchanged_worker": retained,
            "graph_launch": history.bind(plan_path(output)), "native_transport": transport,
            "scoped_cleanup": cleanup, "accepted_task_grade": None, **ordinary_evidence,
        })
        return
    history.record(output / "inflight-worker-qualification.json", {
        "format": "researchlab-original-native-inflight-worker-qualification-v1", "original_trial": watcher.identity,
        "native_result": history.bind(native), "worker": retained, "worker_launch": history.bind(plan_path(output)),
        "native_transport": transport, "scoped_cleanup": cleanup, "accepted_task_grade": None, **ordinary_evidence,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=("oracle", "nop"), default="oracle")
    parser.add_argument("--protected-graph", action="store_true")
    parser.add_argument("--full-ordinary-evidence", action="store_true")
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--launch-sha")
    args = parser.parse_args()
    if args.action == "prepare":
        print(json.dumps(prepare(args.output, args.agent, args.protected_graph, args.full_ordinary_evidence), sort_keys=True))
    elif args.launch_sha:
        asyncio.run(run(args.output, args.agent, args.launch_sha, args.protected_graph, args.full_ordinary_evidence))
    else:
        parser.error("run requires the detached --launch-sha issued by prepare")


if __name__ == "__main__":
    main()
