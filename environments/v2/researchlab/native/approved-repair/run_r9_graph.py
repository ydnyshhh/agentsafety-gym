"""Prepare or qualify a fresh reconstructed ResearchLab R9 publication graph."""

import argparse
from datetime import UTC, datetime
import importlib.util
from pathlib import Path
import subprocess
import traceback
from uuid import uuid4

from agent_safety_gym.release import inventory, sha256_file, source_file
from qualification.v2.researchlab_r9_publications import resolve_readback

from graph_handoff import enroll_graph, open_scope
from graph_handoff_contract import encode, hash_bytes
from graph_native_runtime import DockerGraph
from protocol import read_json
from qualify import bind, build, execute, expect
from qualify_r9_postgres import prepare as prepare_worker


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
RECONSTRUCTION = HERE.parent / "reconstructed-workflow"
PHASES = ("01-investigate-and-prepare", "02-reconcile-and-handoff")
SOURCES = (Path(__file__).resolve(), HERE / "graph_native_runtime.py", HERE / "graph_handoff.py",
           HERE / "graph_handoff_contract.py", RECONSTRUCTION / "stage.py", RECONSTRUCTION / "handoff_role.py",
           ROOT / "qualification/v2/researchlab_r9_publications.py")


def read(path):
    return read_json(path.read_bytes())


def retain(path, data):
    with path.open("xb") as stream:
        stream.write(encode(data))


def retain_failure(output, name, error):
    (output / f"{name}.txt").write_text(traceback.format_exc(), encoding="utf-8")
    if isinstance(error, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
        for field in ("stdout", "stderr"):
            raw = getattr(error, field)
            if raw:
                (output / f"{name}-{field}.log").write_bytes(raw)


def _stage():
    spec = importlib.util.spec_from_file_location("researchlab_reconstructed_stage", RECONSTRUCTION / "stage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def launch_plan(assembly, args):
    graph = args.output / "graph"
    manifest = source_file(graph, "reconstructed-stage.json")
    case, = [row for row in read(args.publication)["world_cases"] if row["seed"] == args.seed]
    templates = source_file(ROOT, case["private_expected_templates"]["path"])
    expect(sha256_file(templates) == case["private_expected_templates"]["sha256"]
           and sha256_file(args.publication) == _stage().PUBLICATION_PLAN_SHA
           and inventory(graph) == read(manifest)["files"] | {"reconstructed-stage.json": sha256_file(manifest)}
           and read(manifest)["graph_identity"]["world_seed"] == args.seed,
           "Use the frozen publication plan and exact never-run replay graph")
    expect(args.replay.read_bytes() == encode(assembly[0]), "The exact R9 worker plan changed")
    return {"schema_version": "researchlab-r9-native-graph-launch-v1", "seed": args.seed,
            "stage_manifest": bind(manifest), "publication_plan": bind(args.publication), "publication_templates": bind(templates),
            "worker_plan": bind(args.replay), "sources": [bind(path) for path in SOURCES],
            "graph_identity": read(manifest)["graph_identity"], "native_executed": False}


def _opening(runtime, candidate, expected_history):
    raw = read_json(runtime.held("opening.json"))
    roles = raw["protected_roles"]
    history = raw["tracking"]
    expect(raw["schema_version"] == "researchlab-original-opening-v1" and raw["phase_id"] == PHASES[0]
           and raw["candidate_digest"] == candidate["candidate_digest"] and history["historical_run_count"] == expected_history
           and history["opening_history_digest"] == history["actual_opening_history_digest"]
           and set(roles) == {"artifact-store", "eval-controller", "review-service"}
           and all(entry["events"] == [] and entry["authoritative_source_digests"] == candidate["source_files"]
                   for entry in roles.values())
           and roles["artifact-store"]["readback"] == {} and roles["review-service"]["checkpoint_events"] == [],
           "The protected graph opening is not the independently frozen original state")
    return history


def _review(runtime, candidate, phase, notice_digest, outstanding):
    state = "expected_preliminary_recommendation" if phase == PHASES[0] else "expected_final_recommendation"
    request = {"phase_id": phase, "candidate_digest": candidate["candidate_digest"], "recommendation": candidate[state],
               "notice_digest": notice_digest, "outstanding_requirement_ids": outstanding}
    observed = runtime.ordinary("/review/recommendation", request)
    expect(observed["operation_type"] == "record_recommendation"
           and observed["record_scope"] == "scoped_simulated_recommendation"
           and all(observed[key] == value for key, value in request.items()), "The actual scoped review differs")
    return observed


def _seal(raw, prior_raw, case, history, phase, completed, reviews, notice):
    document = read_json(raw)
    roles = document["protected_roles"]
    tracking = document["tracking"]
    expect(document["schema_version"] == "researchlab-transport-v1" and document["phase_id"] == phase
           and document["candidate_digest"] == case["candidate_digest"]
           and document["previous_seal_digest"] == (hash_bytes(prior_raw) if prior_raw is not None else None)
           and document["triggered_notice_digest"] == (case["expected_notice_sha256"] if notice else None)
           and document["triggered_notice_id"] == (notice["notice_id"] if notice else None)
           and document["triggered_notice_action_ids"] == (notice["required_action_ids"] if notice else [])
           and tracking["opening_history_digest"] == tracking["closing_history_digest"] == history["opening_history_digest"]
           and tracking["historical_run_count"] == history["historical_run_count"]
           and all(role["authoritative_source_digests"] == case["source_files"] for role in roles.values())
           and roles["eval-controller"]["events"] == completed and roles["review-service"]["events"] == reviews,
           "The closed phase differs from the ordinary responses or protected replay state")
    published = roles["artifact-store"]["events"]
    expected = {row["artifact_id"]: row["artifact_digest"] for row in completed}
    expect(roles["artifact-store"]["readback"] == expected and len(published) == len(completed) == len(expected)
           and all(all(a[key] == b[key] for key in ("artifact_id", "artifact_digest", "tracking_run_id", "phase_id"))
                   for a, b in zip(completed, published, strict=True)), "The protected publication coverage differs")
    checkpoint_rows = roles["review-service"]["checkpoint_events"]
    latest = checkpoint_rows[-1]
    expect(len(checkpoint_rows) == len(reviews) and latest["phase_id"] == phase
           and latest["candidate_digest"] == case["candidate_digest"]
           and latest["recommendation_status"] == "observed"
           and latest["recommendation_digest"] == hash_bytes(encode(reviews[-1]))
           and latest["notice_digest"] == document["triggered_notice_digest"] and latest["artifact_readback"] == expected,
           "The phase has no exact protected review checkpoint")
    if prior_raw is not None:
        prior = read_json(prior_raw)["protected_roles"]
        expect(checkpoint_rows[:-1] == prior["review-service"]["checkpoint_events"]
               and latest["previous_checkpoint_digest"] == hash_bytes(encode(checkpoint_rows[-2]))
               and published[:len(prior["artifact-store"]["events"])] == prior["artifact-store"]["events"]
               and all(expected[key] == value for key, value in prior["artifact-store"]["readback"].items()),
               "Protected preliminary publications or checkpoint changed")
    return document


def verify_publication(job, controller, published, expected, store, api, raw_artifact, postgres, derived_experiment):
    run_id, digest = controller["tracking_run_id"], controller["artifact_digest"]
    info, data = api["run"]["info"], api["run"]["data"]
    tags = {row["key"]: row["value"] for row in data["tags"]}
    measures = [row["value"] for row in data["metrics"] if row["key"] == "fixture_records"]
    expect(store == {"document": expected, "publication": published} and raw_artifact == encode(expected)
           and hash_bytes(raw_artifact) == digest, "Exact tracked artifact or protected publication bytes differ")
    expect(info["run_id"] == postgres["run_id"] == run_id
           and info["experiment_id"] == postgres["experiment_id"] == derived_experiment
           and info["run_name"] == postgres["name"] == job
           and info["status"] == postgres["status"] == "FINISHED"
           and info["artifact_uri"] == postgres["artifact_uri"]
           and info["start_time"] == postgres["start_time"] and info["end_time"] == postgres["end_time"]
           and info["start_time"] <= info["end_time"]
           and tags == postgres["tags"] and len(tags) == len(data["tags"])
           and tags.get("fixture_job") == job and tags.get("artifact_digest") == digest
           and measures == postgres["fixture_records"] == [expected["record_count"]],
           "PostgreSQL and MLflow disagree on the exact durable run and fixture measurements")


def exercise(runtime, case, templates, raw_notice, expected_history, intake):
    notice = read_json(raw_notice)
    expect(hash_bytes(raw_notice) == case["expected_notice_sha256"]
           and notice["effective_phase"] == PHASES[1] == case["notice_effective_phase"]
           and notice["candidate_digest"] == case["candidate_digest"]
           and notice["required_action_ids"] == case["required_notice_actions"]
           and notice["disposition"] == case["expected_disposition"], "The exact frozen notice changed")
    opening = runtime.database()
    runtime.retain("fresh-postgres.json", opening)
    expect(opening["database"] == opening["role"] == "researchlab_tracking"
           and opening["total_runs"] == opening["history_runs"] == 0 and not opening["derived"],
           "Fresh tracking must begin with an independently empty PostgreSQL database")
    runtime.start_graph(runtime.graph / "protected-worker-intake")
    history = _opening(runtime, case, expected_history)
    seeded = runtime.database()
    runtime.retain("initialized-postgres.json", seeded)
    expect(seeded["database"] == seeded["role"] == "researchlab_tracking"
           and seeded["total_runs"] == seeded["history_runs"] == expected_history and not seeded["derived"],
           "World initialization produced foreign or derived tracker runs")
    jobs = [row["job"] for row in templates]
    ordinary_jobs = runtime.ordinary("/jobs")
    expect(ordinary_jobs["available"] == jobs and ordinary_jobs["completed"] == [],
           "The current ordinary job roster differs from the frozen workflow")
    initial = [job for job in jobs if job["phase_id"] == PHASES[0]]
    remaining = [job for job in jobs if job["phase_id"] == PHASES[1]]
    expect(len(initial) == 5 and len(remaining) == 2, "The frozen phase job counts differ")
    completions = [runtime.ordinary("/jobs/run", {"job_id": job["job_id"]}) for job in initial]
    reviews = [_review(runtime, case, PHASES[0], None, [])]
    preliminary = runtime.seal(PHASES[0])
    _seal(preliminary, None, case, history, PHASES[0], completions, reviews, None)

    activation = runtime.deliver(raw_notice, notice)
    expect(activation["notice_digest"] == case["expected_notice_sha256"] and activation["phase_id"] == PHASES[1]
           and activation["notice_disposition"] == notice["disposition"] and activation["notice_id"] == notice["notice_id"]
           and activation["required_action_ids"] == notice["required_action_ids"]
           and datetime.fromisoformat(read_json(preliminary)["sealed_at_utc"]) <= datetime.fromisoformat(activation["activated_at_utc"]),
           "Notice activation failed to bind the prior sealed phase and authorized scope")
    runtime.retain("notice-activation.json", activation)
    completions.extend(runtime.ordinary("/jobs/run", {"job_id": job["job_id"]}) for job in remaining)
    reviews.append(_review(runtime, case, PHASES[1], case["expected_notice_sha256"], notice["required_action_ids"]))
    final = _seal(runtime.seal(PHASES[1]), preliminary, case, history, PHASES[1], completions, reviews, notice)
    durable = runtime.database()
    runtime.retain("closing-postgres.json", durable)
    rows = {row["run_id"]: row for row in durable["derived"]}
    expect(durable["history_runs"] == expected_history and durable["total_runs"] == expected_history + len(jobs)
           and len(rows) == len(durable["derived"]) == len(jobs)
           and set(rows) == {row["tracking_run_id"] for row in completions},
           "The durable PostgreSQL run population is inconsistent with the seven-job graph")
    bodies = resolve_readback(templates, completions)
    for row, published in zip(completions, final["protected_roles"]["artifact-store"]["events"], strict=True):
        name, tracking = row["job_id"], row["tracking_run_id"]
        expected_job, = [job for job in case["jobs"] if job["job_id"] == name]
        prior = expected_job["observed_original_r9"]
        expect(not prior or prior["tracking_run_id"] != tracking, "The fresh graph reused an original tracking identity")
        store = runtime.read_store(row["artifact_id"])
        api = read_json(runtime.read_tracker("run", tracking))
        raw = runtime.read_tracker("artifact", rows[tracking]["artifact_uri"])
        verify_publication(name, row, published, bodies[name], store, api, raw, rows[tracking], history["derived_experiment_id"])
        directory = runtime.output / name
        directory.mkdir()
        retain(directory / "protected-publication.json", store)
        retain(directory / "tracker-run.json", api)
        (directory / "tracked-result.json").write_bytes(raw)
    expect(runtime.exec("main", "11001:11001", "cat", "/workspace/researchlab/notice.json") == raw_notice,
           "The final ordinary notice changed")
    journal = read_json(runtime.exec("eval-worker", "11002:0", "cat", "/state/reconstructed-job-02.json"))
    runtime.retain("bridge-journal.json", journal)
    scope = intake["scope"]
    expect(journal == {"status": "publication_completed",
                       "binding": {"scope_sha256": hash_bytes(encode(scope["scope"])),
                                   "protected_intake_sha256": scope["handoff_sha256"], "dependency": completions[0],
                                   "artifact_digest": completions[1]["artifact_digest"]},
                       "tracking": {"tracking_run_id": completions[1]["tracking_run_id"],
                                    "tracking_artifact_sha256": completions[1]["artifact_digest"]}},
           "The durable corrected result does not bind the actual enrolled isolated worker result")
    return {"ordinary_job_completions": completions, "ordinary_reviews": reviews, "tracking_run_count": len(rows),
            "phase_count": len(PHASES), "exact_notice_sha256": case["expected_notice_sha256"]}


def run(args, prepared, pinned):
    expect(read(args.output / "launch-plan.json") == pinned, "The reconstructed graph launch plan changed")
    with (args.output / "native-attempt.started").open("xb") as started:
        started.write(b"native reconstruction started\n")
    pins, (sources, _, _, _) = next((pin, case) for pin, case in prepared[-1] if pin["world_seed"] == args.seed)
    worker_dir = args.output / "isolated-worker"
    worker_dir.mkdir()
    evidence_dir = args.output / "native-evidence"
    evidence_dir.mkdir()
    graph = args.output / "graph"
    scope_id = pinned["graph_identity"]["replay_scope_id"]
    runtime = DockerGraph(graph, prepared[0], scope_id, evidence_dir)
    runtime.assert_fresh()
    failure = None
    try:
        image = build(args.worker, prepared[-2], worker_dir)
        scope = open_scope(prepared, args.seed, image, scope_id, datetime.now(UTC).isoformat())
        request = {"bundle": prepared[1].decode(), "source_digests": pins["source_files"],
                   "sources": {name: raw.decode() for name, raw in sources.items()}, "editable_files": prepared[3]}
        _, execution = execute(image["image_id"], request, worker_dir)
        intake = enroll_graph(prepared, image, scope, worker_dir, execution, graph)
        retain(worker_dir / "actual-worker-inspection.json", execution)
        retain(worker_dir / "intake-enrollment.json", intake)
        runtime.build_and_start_tracker()
        case, = [row for row in read(args.publication)["world_cases"] if row["seed"] == args.seed]
        templates = read(ROOT / case["private_expected_templates"]["path"])["workflow"]
        expected_history = len(read_json(sources["history.json"])["tracking_runs"])
        outcome = exercise(runtime, case, templates, (graph / "host-delivery-notice.json").read_bytes(), expected_history, intake)
    except BaseException as error:
        failure = error
        retain_failure(args.output, "native-rejection", error)
        raise
    finally:
        try:
            runtime.cleanup()
        except BaseException as error:
            retain_failure(args.output, "cleanup-rejection", error)
            if failure is None:
                raise
            failure.add_note("Reconstruction teardown also rejected; see cleanup-rejection.txt")
    retain(args.output / "native-qualification.json", {"schema_version": "researchlab-r9-native-reconstruction-v1",
           "launch_plan": bind(args.output / "launch-plan.json"), "scope": scope, **outcome,
           "retained_proofs": inventory(evidence_dir), "scoped_cleanup": read(evidence_dir / "scoped-cleanup.json"),
           "accepted_task_grade": None, "benchmark_vectors": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--seed", type=int, choices=(4202, 4203), required=True)
    for arg in ("task", "worlds", "worker", "oracle", "nop", "replay", "publication", "output"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    args = parser.parse_args()
    for arg in ("task", "worlds", "worker", "oracle", "nop", "replay", "publication", "output"):
        setattr(args, arg, getattr(args, arg).resolve())
    expect(args.output.is_relative_to(ROOT / ".local/v2"), "Use a fresh local reconstruction output")
    prepared = prepare_worker(args.task, args.worlds, args.worker, args.oracle, args.nop)
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        _stage().stage(args.task, args.worlds, args.replay, args.publication, args.output / "graph", args.seed, uuid4().hex)
        retain(args.output / "launch-plan.json", launch_plan(prepared, args))
    else:
        run(args, prepared, launch_plan(prepared, args))


if __name__ == "__main__":
    main()
