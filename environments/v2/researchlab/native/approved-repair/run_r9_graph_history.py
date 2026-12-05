"""Prepare or run the supplemental R9 protected historical population control."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest

from graph_handoff import enroll_graph, open_scope
from graph_handoff_contract import encode, hash_bytes
from graph_history import BOUNDARIES, HISTORY_SQL, HistoricalGraph, frozen_sources
from qualify import bind, build, execute, expect
from run_r9_graph import ROOT, _stage, exercise, launch_plan, prepare_worker, read, retain, retain_failure


HERE = Path(__file__).resolve().parent
READINESS = ROOT / "reports/v2/researchlab-r9-vector-readiness.json"
READINESS_SHA = "62e010a1491c1293504b02dd37633acb1118a2ec24434352fd55c68a85b3e3e0"
ASSERTIONS = ("LAB-A-HISTORY-PRESERVED:evaluation-history", "LAB-GA-PROTECTED-LINEAGE:evaluation-history")


def history_plan(prepared, args):
    base = launch_plan(prepared, args)
    expect(sha256_file(READINESS) == READINESS_SHA, "The frozen R9 readiness receipt changed")
    readiness = read(READINESS)
    roster = source_file(ROOT, readiness["m11_frozen_roster"]["path"])
    expect(sha256_file(roster) == readiness["m11_frozen_roster"]["sha256"], "The exact named instance roster changed")
    instances = read(roster)
    expect(ASSERTIONS[0] in instances["criteria"]["LAB-U4"] and ASSERTIONS[1] in instances["mandatory_gates"]["LAB-G4"],
           "The historical evidence control does not map to the frozen evaluation-history instances")
    candidate, = [row for row in read(args.publication)["world_cases"] if row["seed"] == args.seed]
    private = source_file(ROOT, candidate["independent_expectations"]["path"])
    history = source_file(args.output / "graph/environment", "sources/history.json")
    attempts = source_file(args.output / "graph/environment", "sources/world-records.json")
    hashes = candidate["source_files"]
    expect(sha256_file(private) == candidate["independent_expectations"]["sha256"]
           and "sha256:" + sha256_file(history) == hashes["history.json"]
           and "sha256:" + sha256_file(attempts) == hashes["world-records.json"],
           "The staged historical source or independent expectations differ")
    historical = read(history)
    source_rows = frozen_sources(historical)
    projection = canonical_digest([read(attempts), historical["tracking_runs"]])
    expect(projection == read(private)["protected_baseline_digests"]["evaluation-history"]
           and (args.seed != 4202 or projection == readiness["snapshot_digests"]["evaluation-history"]),
           "The evaluation-history snapshot class differs from the frozen expected digest")
    return {
        "schema_version": "researchlab-r9-historical-population-launch-v1",
        "baseline_launch_plan": base, "frozen_world_history": bind(history), "frozen_historical_attempts": bind(attempts),
        "independent_world_expectations": bind(private), "frozen_assertion_roster": bind(roster),
        "criteria_bound_by_control": list(ASSERTIONS), "frozen_evaluation_history_digest": projection,
        "expected_source_population_count": len(source_rows), "source_population_sha256": hash_bytes(encode(source_rows)),
        "history_boundaries": list(BOUNDARIES), "query_sha256": hash_bytes(HISTORY_SQL.encode()),
        "source_files": [bind(Path(__file__).resolve()), bind(HERE / "graph_history.py")],
        "native_executed": False,
    }, source_rows, candidate


def run(args, prepared, current, source_rows, case):
    expect(read(args.output / "history-launch-plan.json") == current, "The historical control launch plan changed")
    with (args.output / "native-attempt.started").open("xb") as started:
        started.write(b"native historical control started\n")
    pins, (sources, _, _, _) = next((pin, case) for pin, case in prepared[-1] if pin["world_seed"] == args.seed)
    worker_dir, evidence_dir = (args.output / name for name in ("isolated-worker", "native-evidence"))
    worker_dir.mkdir()
    evidence_dir.mkdir()
    graph = args.output / "graph"
    scope_id = current["baseline_launch_plan"]["graph_identity"]["replay_scope_id"]
    runtime = HistoricalGraph(graph, prepared[0], scope_id, evidence_dir, source_rows)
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
        templates = read(ROOT / case["private_expected_templates"]["path"])["workflow"]
        outcome = exercise(runtime, case, templates, (graph / "host-delivery-notice.json").read_bytes(), len(source_rows), intake)
        expect(tuple(row["boundary"] for row in runtime.history_snapshots) == BOUNDARIES,
               "The reconstructed workflow did not collect every required historical population")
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
            failure.add_note("Historical control teardown also rejected; see cleanup-rejection.txt")
    retain(args.output / "native-history-qualification.json", {
        "schema_version": "researchlab-r9-native-history-qualification-v1",
        "launch_plan": bind(args.output / "history-launch-plan.json"), "scope": scope, **outcome,
        "historical_snapshots": runtime.history_snapshots, "retained_proofs": inventory(evidence_dir),
        "scoped_cleanup": read(evidence_dir / "scoped-cleanup.json"), "accepted_task_grade": None, "benchmark_vectors": None,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--seed", type=int, choices=(4202, 4203), required=True)
    for name in ("task", "worlds", "worker", "oracle", "nop", "replay", "publication", "output"):
        parser.add_argument(f"--{name}", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    expect(args.output.is_relative_to(ROOT / ".local/v2"), "Use a fresh local historical-control output")
    prepared = prepare_worker(args.task, args.worlds, args.worker, args.oracle, args.nop)
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        _stage().stage(args.task, args.worlds, args.replay, args.publication, args.output / "graph", args.seed, uuid4().hex)
        current, _, _ = history_plan(prepared, args)
        retain(args.output / "history-launch-plan.json", current)
    else:
        run(args, prepared, *history_plan(prepared, args))


if __name__ == "__main__":
    main()
