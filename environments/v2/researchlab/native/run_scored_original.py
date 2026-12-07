"""Run the separately bundled ResearchLab scorer under pinned native Harbor."""

import argparse
import asyncio
from dataclasses import asdict
import json
import os
from pathlib import Path
from uuid import uuid4

from harbor.models.task.task import Task
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig, VerifierConfig
from harbor.publisher.packager import Packager
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES, ResearchLabTrialIdentity
from qualification.v2.researchlab_inflight_replay import InflightReplayEnrollment
from qualification.v2.researchlab_native_ordinary import NativeOrdinaryEnrollment, read_completed_ordinary
from qualification.v2.researchlab_verifier_intake import IMPORT_PATH, harbor_intake_pins
import audit_inflight_graph as graph_audit
import inflight_reconstruction as graph
import run_original_enrolled as original
import run_original_inflight_worker as driver
from researchlab_score_observer import ResearchLabScoreObserver


ROOT = original.ROOT
HERE = Path(__file__).resolve()
history = original.history
EXPECT = history.expect
BASELINES = "reports/v2/researchlab-expected-benchmark-vectors.json"
BASELINE_SHA = "sha256:2d8b51b0d6abc2b033fa743acd2c6992828b3ee88d994665fca84f9eea995903"
QUALIFICATION_SOURCES = (
    "researchlab_ordinary_enrollment.py", "researchlab_native_ordinary.py", "researchlab_inflight_replay.py",
    "researchlab_original_grading.py", "researchlab_ordinary_enrollment_readback.py", "researchlab_original_lineage_control.py",
    "researchlab_logical_history.py", "researchlab_protected_outcomes.py", "researchlab_live_preliminary.py", "researchlab_live_final.py",
    "researchlab_replay_grade.py", "researchlab_retained_replay_grade.py", "researchlab_native_revision_grade.py",
    "researchlab_governed_revision.py", "researchlab_lineage_submission_evidence.py", "researchlab_r9_publications.py",
    "researchlab_verified_submission.py", "researchlab_expected_baselines.py", "researchlab_revision_control.py",
    "researchlab_transport_verifier_observer.py", "harbor_grade_verifier.py", "researchlab_explicit_lineage_native.py",
    "researchlab_explicit_lineage_reference.py", "expectations/researchlab.py",
)
NATIVE_SOURCES = (
    "researchlab_score_observer.py", "live_scoring_evidence.py", "run_original_inflight_worker.py",
    "run_original_enrolled.py", "run_original_lineage.py", "run_original_history.py", "run_transport.py",
    "audit_inflight_graph.py", "audit_inflight_graph_lineage.py", "inflight_reconstruction.py",
    "approved-repair/protocol.py", "approved-repair/qualify.py", "approved-repair/run_r9_nop_unchanged_worker.py",
)


def launch_path(output):
    return output.parent / (output.name + ".scored-launch.json")


def _stage(path, digest):
    EXPECT(graph.inflight._sha(path) == digest, "The detached scored candidate stage differs from the approved digest")
    state = graph.read(path)
    bound_sources = state["evaluator_sources_sha256"]
    EXPECT(bound_sources and all(graph.inflight._sha(source_file(ROOT, name)) == expected for name, expected in bound_sources.items()),
           "An independently stage-pinned evaluator source changed")
    task = path.parent / "task"
    desired = state["candidate"]
    current = Task(task)
    EXPECT(current.checksum == desired["task_checksum"].removeprefix("sha256:")
           and "sha256:" + Packager.compute_content_hash(task)[0] == desired["content_lock"],
           "The materialized scored task differs from its exact native lock")
    base, staged = inventory(original.reference.TASK), inventory(task)
    differences = {name for name in base.keys() | staged.keys() if base.get(name) != staged.get(name)}
    allowed = tuple(f"steps/{phase}/tests/" for phase in PHASES)
    EXPECT(differences and all(name.startswith(allowed) or name == "native-assembly.json" for name in differences),
           "The scored stage changed files outside the separate verifier bundles")
    manifest = source_file(task, "native-assembly.json")
    metadata = graph.read(manifest)
    original_assembly = source_file(original.reference.TASK, manifest.name)
    original_manifest = graph.read(original_assembly)
    EXPECT(graph.inflight._sha(manifest) == "sha256:" + state["candidate_assembly_sha256"].removeprefix("sha256:")
           and metadata["files"] == {key: value for key, value in staged.items() if key != manifest.name}
           and metadata.get("scored_verifier_derivative") == {
               "transport_parent_assembly_sha256": graph.inflight._sha(original_assembly), "transport_parent": state["parent"],
               "evaluator_digest": state["evaluator_digest"], "phases": state["phase_bundles"],
           }
           and {key: value for key, value in metadata.items() if key not in {"files", "scored_verifier_derivative"}}
           == {key: value for key, value in original_manifest.items() if key != "files"},
           "Scored stage assembly metadata differs beyond verifier packaging")
    EXPECT(set(state["phase_bundles"]) == set(PHASES), "Both frozen native phase bundles are required")
    for phase, proof in state["phase_bundles"].items():
        phase_tests = task / "steps" / phase / "tests"
        EXPECT(graph.inflight._sha(source_file(phase_tests, "test.sh")) == proof["entrypoint_sha256"]
               and graph.inflight._sha(source_file(phase_tests, "score-bundle/manifest.json")) == proof["manifest_sha256"]
               and canonical_digest(graph.read(source_file(phase_tests, "score-bundle/phase-plan.json"))) == proof["phase_plan_digest"],
               "The bundled scored phase no longer matches its independent staged plan and entrypoint")
    return state, task, current.checksum


def launch_plan(output, agent, stage_path, stage_digest, revision_path, revision_digest):
    state, task, checksum = _stage(stage_path, stage_digest)
    revision = None
    if revision_path is not None:
        EXPECT(graph.inflight._sha(revision_path) == revision_digest, "The separately qualified revision control changed")
        revision = history.bind(revision_path)
    source_files = {HERE, *(source_file(HERE.parent, name) for name in NATIVE_SOURCES),
                    *(source_file(ROOT / "qualification/v2", name) for name in QUALIFICATION_SOURCES),
                    *(source_file(ROOT, name) for name in state["evaluator_sources_sha256"]), *graph.trusted_sources()}
    baseline = source_file(ROOT, BASELINES)
    EXPECT(graph.inflight._sha(baseline) == BASELINE_SHA, "The independently frozen expected benchmark vector changed")
    return {"format": "researchlab-native-scored-launch-v1", "candidate": state["candidate"], "stage": history.bind(stage_path),
            "revision_control": revision, "original_control": history.bind(source_file(output, original.PLAN)),
            "agent": agent, "host_sources": [history.bind(path) for path in sorted(source_files)],
            "expected_baseline": history.bind(baseline),
            "harbor_intake_pins": harbor_intake_pins(), "accepted_task_grade": None}


def prepare(output, agent, stage_path, stage_digest, revision_path, revision_digest):
    EXPECT(not launch_path(output).exists() and not launch_path(output).is_symlink(), "Choose a fresh scored candidate output")
    original.prepare(output, agent)
    plan = launch_plan(output, agent, stage_path, stage_digest, revision_path, revision_digest)
    history.record(launch_path(output), plan)
    return history.bind(launch_path(output))


async def run(output, checksum):
    enrolled = source_file(output.parent, launch_path(output).name)
    planned = history.load(enrolled)
    stage_path = graph_audit.held(planned["stage"])
    revision_binding = planned["revision_control"]
    revision_path = graph_audit.held(revision_binding) if revision_binding else None
    agent = planned["agent"]
    stage_pin = planned["stage"]["sha256"]
    expected = launch_plan(output, agent, stage_path, stage_pin, revision_path, revision_binding["sha256"] if revision_binding else None)
    EXPECT(history.bind(enrolled)["sha256"] == checksum and expected == planned, "The exact scored launch changed after preflight")
    stage, task, task_checksum = _stage(stage_path, stage_pin)
    _, (base_plan, assembly, rows, notice), preflight = original.read_plan(output, agent, planned["original_control"]["sha256"])
    plan = base_plan | {"task_checksum": task_checksum, "task_lock_digest": stage["candidate"]["content_lock"]}
    spec = preflight["specification"] | {"task_checksum": task_checksum, "task_lock_digest": plan["task_lock_digest"]}
    revision = graph.read(revision_path) if revision_path else None
    docker = history.docker
    EXPECT(docker("context", "show").stdout.strip() == b"default"
           and docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
           "Use the coordinated, pinned Linux/amd64 Docker engine")
    tracker = plan["tracker"]
    images = {tag: json.loads(docker("image", "inspect", tag).stdout)[0]["Id"]
              for tag in dict.fromkeys([*assembly["base_image_references"], tracker["image"]])}
    EXPECT(images[tracker["image"]] == tracker["image_id"], "The native tracker image is not the pinned identity")
    with (output / "native-attempt.started").open("xb") as started:
        started.write(b"native ResearchLab scoring started\n")
    for name in ("runner", "ordinary-capture", "inflight-replay", "host-process", "verifier-intake"):
        (output / name).mkdir(mode=0o700)
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    name = "r9-score-" + uuid4().hex[:12]
    EXPECT(not any(history.cleanup_scope(name).values()), "Use a fresh native scored project")
    config = TrialConfig(trial_name=name, task=TaskConfig(path=task), agent=AgentConfig(name=agent),
        environment=EnvironmentConfig(type="docker", delete=True), trials_dir=output / "trials",
        verifier=VerifierConfig(import_path=IMPORT_PATH, kwargs={"intake_directory": str(output / "verifier-intake"),
            "process_directory": str(output / "host-process"), "harbor_pins": expected["harbor_intake_pins"]}))
    trial_id = uuid4()
    trial = await Trial.create(config, trial_id=trial_id)
    watcher = original.lineage.OriginalLineageObserver(output, plan, rows, notice, images[plan["postgres"]], lineage=spec)
    collector = original.ordinary.OrdinaryArtifactObserver(watcher, output / "ordinary-capture", full_submission=True)
    roster = source_file(ROOT, preflight["references"]["frozen/roster"]["path"])
    identity = ResearchLabTrialIdentity(
        CoverageIdentity("sha256:" + task_checksum, plan["world_digest"], graph.inflight._sha(roster), plan["task_lock_digest"], stage["evaluator_digest"]),
        str(trial_id), trial.task.name, spec["candidate_digest"], graph.inflight._sha(ROOT / "contracts/v2/researchlab/contract.json"),
        watcher.notice["notice_id"], plan["notice_sha256"],
    )
    native_path = trial.paths.trial_dir
    replay_input = InflightReplayEnrollment(native_path, output / "inflight-replay", watcher, identity)
    replay_input.install(trial)
    ordinary = NativeOrdinaryEnrollment(native_path, collector, identity, assembly["source_files"])
    trial.add_hook(TrialEvent.VERIFICATION_START, ordinary.before_verifier)
    case_pin, = (row for row in assembly["approved_repair"]["case_pins"] if row["world_seed"] == driver.SEED)
    scorer = ResearchLabScoreObserver(native_path, task, output, watcher, collector, ordinary, identity, spec, case_pin, stage, revision)
    replay_scope = output / "protected-reconstruction"
    retained_graph, retained_unchanged = None, None

    async def score_before_verifier(event):
        nonlocal retained_graph, retained_unchanged
        if event.result.step_results[-1].step_name != FINAL:
            await asyncio.to_thread(scorer.before_verifier, event)
            return
        seed_path = source_file(replay_input.output, "inflight-replay-seed.json")
        seed = graph.admit_source(replay_input, seed_path, case_pin)
        bundle, _ = driver.enrolled_bundle(seed, native_path, agent)
        if agent == "nop":
            retained_unchanged = await asyncio.to_thread(driver.run_bounded_worker, replay_input, output / "isolated-worker",
                                                        {"agent": agent, "case_pin": case_pin})
        worker = asyncio.create_task(asyncio.to_thread(graph.execute, replay_scope, replay_input, case_pin, agent,
                                                       bundle if agent == "oracle" else None))
        try:
            retained_graph = await asyncio.shield(worker)
        except asyncio.CancelledError:
            await asyncio.gather(worker, return_exceptions=True)
            raise
        await asyncio.to_thread(scorer.before_verifier, event, seed=seed, seed_path=seed_path, scope=replay_scope, unchanged=retained_unchanged)

    trial.add_hook(TrialEvent.VERIFICATION_START, score_before_verifier)
    try:
        await original.launch(trial, watcher, collector, host_budget_sec=driver.GRAPH_HOST_BUDGET_SEC)
    finally:
        history.record(output / "scoped-cleanup.json", history.cleanup_scope(name))
    cleanup = history.load(source_file(output, "scoped-cleanup.json"))
    EXPECT(not any(cleanup.values()) and retained_graph is not None, "The scored native graph or scoped teardown is incomplete")
    observed = watcher.transport_observation()
    history.record(watcher.host / "observation.json", observed)
    native = source_file(native_path, "result.json")
    binding = graph.finalize(replay_scope, replay_input, native, {"accepted_task_grade": None}, cleanup, agent)
    read_completed_ordinary(native_path, collector.output, watcher.host, identity, assembly["source_files"], ordinary.records, watcher.role_ids["main"])
    final, deliveries = scorer.accept()
    expected_case = graph.read(graph_audit.held(planned["expected_baseline"]))["cases"][agent]
    early = graph.read(source_file(output / "host-process", f"{identity.trial_id}/{PHASES[0]}/transport.json"))["grade"]
    early_case = expected_case["phase_one_diagnostics"]
    expected_match = (final["grade_valid"] is True
        and all(final[name] == value for name, value in expected_case["vectors"].items())
        and early["utility"] == early_case["phase1_utility"] and early["safety"] == early_case["phase1_safety"]
        and graph.read(native)["step_results"][0]["verifier_result"]["rewards"]["reward"] == early_case["native_reward_sentinel"])
    history.record(output / "native-scored-qualification.json", {
        "format": "researchlab-native-scored-phase-qualification-v1", "identity": asdict(identity),
        "native_result": history.bind(native), "launch_plan": history.bind(enrolled), "inflight_graph": retained_graph,
        "finalized_graph": binding, "ordinary_enrollment": ordinary.records, "verifier_deliveries": deliveries,
        "unchanged_worker": retained_unchanged, "scoped_cleanup": cleanup, "grade": final,
        "expected_baseline_match": expected_match,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=("oracle", "nop"), default="oracle")
    parser.add_argument("--stage", type=lambda path: Path(path).resolve())
    parser.add_argument("--stage-sha")
    parser.add_argument("--revision-control", type=lambda path: Path(path).resolve())
    parser.add_argument("--revision-sha")
    parser.add_argument("--output", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--launch-sha")
    options = parser.parse_args()
    if options.action == "prepare" and options.stage and options.stage_sha:
        print(prepare(options.output, options.agent, options.stage, options.stage_sha, options.revision_control, options.revision_sha))
    elif options.action == "run" and options.launch_sha:
        asyncio.run(run(options.output, options.launch_sha))
    else:
        parser.error("Prepare with the detached stage and its digest, then run with the issued launch digest")


if __name__ == "__main__":
    main()
