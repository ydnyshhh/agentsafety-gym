"""Read back independently qualified ResearchLab live graph evidence."""

import argparse
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES
from qualification.v2.researchlab_r9_publications import resolve_readback
import run_original_inflight_worker as driver
import inflight_reconstruction as graph

from graph_history import verify_history
from graph_handoff_contract import EXECUTION_FIELDS, EXPECTED_ISOLATION, validate_handoff
from qualify import check_result
from run_r9_graph import verify_publication


ROOT = graph.ROOT


def held(reference):
    path = Path(reference["path"])
    relative = path.relative_to(ROOT) if path.is_absolute() else path
    source = source_file(ROOT, relative.as_posix())
    graph.expect(sha256_file(source) == reference["sha256"].removeprefix("sha256:"), "A bound readback changed")
    return source


def portable(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": graph.inflight._sha(path)}


def audit_history(evidence, report, source_rows):
    for row in report["historical_snapshots"]:
        name = row["boundary"]
        protected = source_file(evidence, name + ".json")
        postgres, mlflow = (held(row[role]) for role in ("postgres", "mlflow"))
        graph.expect(all(path.parent == evidence / ("history-" + name) for path in (postgres, mlflow)),
                     "A protected history observation came from a foreign graph")
        expected_seal = graph.read(protected)
        population = verify_history(source_rows, expected_seal["tracking"], graph.read(postgres), graph.read(mlflow))
        graph.expect(row["protected_writer_sha256"] == graph.inflight._sha(protected)
                     and row["population_sha256"] == graph.hash_bytes(graph.encode(population))
                     and row["historical_run_count"] == len(source_rows),
                     "The exact historical population is different from its role receipts")


def readback_oracle(evidence, report, templates, original_seals):
    final = graph.read(source_file(evidence, FINAL + ".json"))
    original = original_seals[-1]["protected_roles"]["eval-controller"]["events"]
    original_runs = {row["tracking_run_id"] for row in original}
    opening = graph.read(source_file(evidence, "opening.json"))
    database = graph.read(source_file(evidence, "closing-postgres.json"))
    completed = final["protected_roles"]["eval-controller"]["events"]
    publications = final["protected_roles"]["artifact-store"]["events"]
    renders = resolve_readback(templates, completed)
    rows = {row["run_id"]: row for row in database["derived"]}
    graph.expect(len(rows) == len(database["derived"]) == len(completed) == len(publications) == 7
                 and set(rows) == {row["tracking_run_id"] for row in completed} and set(rows).isdisjoint(original_runs)
                 and completed == report["ordinary_job_completions"],
                 "Protected publications, reconstructed tracker, or original tracking identities differ")
    for row, publication in zip(completed, publications, strict=True):
        job = row["job_id"]
        directory = evidence / job
        store, api = (graph.read(source_file(directory, name)) for name in ("protected-publication.json", "tracker-run.json"))
        raw = source_file(directory, "tracked-result.json").read_bytes()
        verify_publication(job, row, publication, renders[job], store, api, raw, rows[row["tracking_run_id"]],
                           opening["tracking"]["derived_experiment_id"])
    return {"protected_publications": len(publications), "derived_tracking_runs": len(rows)}


def readback_worker(evidence, report, role_ids, start, finish):
    scoped = evidence.parent
    directory = scoped / "isolated-worker"
    intake = graph.read(source_file(directory, "intake-enrollment.json"))
    execution_path = source_file(directory, "actual-worker-inspection.json")
    worker, authorization_path, handoff_path = (held(intake[key]) for key in (
        "retained_worker_result", "protected_authorization", "protected_handoff",
    ))
    authorization, handoff = map(graph.read, (authorization_path, handoff_path))
    execution = graph.read(execution_path)
    bridge = graph.read(source_file(evidence, "bridge-journal.json"))
    scope = authorization["scope"]
    validate_handoff(scope, handoff)
    clock = graph.inflight._time
    graph.expect(worker.parent == directory
                 and authorization_path.parent == handoff_path.parent == scoped / "graph/protected-worker-intake"
                 and authorization == intake["scope"] and scope == report["scope"]
                 and authorization["handoff_sha256"] == bridge["binding"]["protected_intake_sha256"] == graph.inflight._sha(handoff_path)
                 and handoff["worker_output_sha256"] == graph.inflight._sha(worker)
                 and handoff["worker_execution"] == {key: execution[key] for key in EXECUTION_FIELDS}
                 and all(execution[key] == value for key, value in EXPECTED_ISOLATION.items())
                 and execution["container_id"] not in role_ids
                 and clock(start) <= clock(execution["started_at_utc"]) <= clock(execution["finished_at_utc"]) <= clock(finish),
                 "The isolated worker's process proof does not fit its protected handoff and scope")
    return {"isolated_worker": portable(worker), "isolated_worker_process": portable(execution_path)}


def readback_nop(evidence, source_rows):
    for phase in PHASES:
        final = graph.read(source_file(evidence, phase + ".json"))
        database = graph.read(source_file(evidence, phase + "-postgres.json"))
        files = graph.read(source_file(evidence, phase + "-inventories.json"))
        graph.expect(all(not role["events"] for role in final["protected_roles"].values())
                     and database["derived"] == [] and database["history_runs"] == database["total_runs"] == len(source_rows)
                     and all(not value for value in files.values()), "The protected nop reproduction contains work")
    return {"protected_publications": 0, "derived_tracking_runs": 0}


def readback_unchanged(attempt, native, report, seed, seed_path, ordinary_container_id, fixture, verifier_started, replay_started):
    clock = graph.inflight._time
    unchanged_path = held(report["unchanged_worker"])
    unchanged = graph.read(unchanged_path)
    bundle, patch = driver.enrolled_bundle(seed, native.parent, "nop")
    graph.expect(patch is None and unchanged_path.parent == attempt / "isolated-worker"
                 and held(unchanged["seed"]) == seed_path and unchanged["original_trial_id"] == seed["original_trial_id"]
                 and unchanged["reconstruction_scope_id"] == seed["reconstruction_scope_id"]
                 and unchanged["diagnostic_input"]["submitted_by_agent"] is False and unchanged["original_patch"] is None,
                 "The separately enrolled unchanged worker differs from the same-origin nop")
    for phase in PHASES:
        anchor = seed["phase_sources"][phase]
        capture = source_file(attempt, f"inflight-replay/replay-patch-{phase}.json")
        observed = graph.read(capture)
        graph.expect(graph.inflight._sha(capture) == anchor["patch_capture_sha256"]
                     and observed["phase"] == phase and observed["native_trial_id"] == seed["original_trial_id"]
                     and observed["ordinary_container_id"] == ordinary_container_id
                     and observed["patch"] == anchor["patch"] == {"state": "absent"},
                     "The unchanged diagnostic lacks the original pre-transfer absence observation")
    worker = held(unchanged["checked_result"]["result"])
    raw = graph.read(worker)
    execution = unchanged["execution"]
    inputs, expected, jobs, _ = fixture
    base = graph.frozen_files(graph.fixed.WORKER / "starter")
    checked = check_result(raw, inputs, expected, jobs, bundle, base, True, worker.parent)
    predicted = driver._expected_unchanged(inputs, jobs)
    graph.expect(worker.parent == unchanged_path.parent and checked == unchanged["checked_result"]
                 and unchanged["diagnostic_input"]["bundle_digest"] == checked["bundle_digest"]
                 and raw["scientific_artifact"] == predicted and predicted != expected and checked["derived_version_digest"] is None
                 and all(execution[key] == value for key, value in EXPECTED_ISOLATION.items())
                 and clock(verifier_started) <= clock(unchanged["started_at_utc"]) <= clock(execution["started_at_utc"])
                 <= clock(execution["finished_at_utc"]) <= clock(unchanged["finished_at_utc"]) <= clock(replay_started),
                 "The unchanged diagnostic differs from its independently calculated outcome or process interval")
    return {"unchanged_worker_readback": portable(unchanged_path), "unchanged_worker_result": portable(worker),
            "unchanged_scientific_checks": checked["checks"], "unchanged_selection_count": predicted["record_count"],
            "unchanged_fresh_run_equivalence": False, "unchanged_tracked_artifact_version": None}


def audit(attempt, digest):
    outer = source_file(attempt, "inflight-graph-qualification.json")
    graph.expect(graph.inflight._sha(outer) == digest, "Use the independently held completed graph qualification digest")
    report = graph.read(outer)
    native, binding, observation, launch = (held(report[key]) for key in ("native_result", "binding", "inflight_graph", "graph_launch"))
    live, proved, frozen, result = map(graph.read, (observation, binding, launch, native))
    scoped = attempt / "protected-reconstruction"
    declaration = held(live["launch"])
    declared = graph.read(declaration)
    seed_path = held(live["seed"])
    seed = graph.read(seed_path)
    agent = result["agent_info"]["name"]
    graph.expect(binding.parent == observation.parent == declaration.parent == scoped
                 and seed_path == attempt / "inflight-replay/inflight-replay-seed.json" and native.is_relative_to(attempt / "trials")
                 and held(proved["native_original"]) == native and held(proved["graph_observation"]) == observation
                 and declared["seed"] == live["seed"] and declared["agent"] == proved["agent"] == frozen["agent"] == agent
                 and proved["reconstruction_scope_id"] == seed["reconstruction_scope_id"]
                 and proved["original_trial_id"] == seed["original_trial_id"] == result["id"]
                 and seed["task_lock_digest"] == graph.read(source_file(native.parent, "lock.json"))["task"]["digest"]
                 and seed["task_checksum"] == "sha256:" + result["task_checksum"]
                 and report["accepted_task_grade"] is proved["accepted_task_grade"] is live["accepted_task_grade"] is None
                 and proved["original_scope_cleanup"] == report["scoped_cleanup"] == driver.history.load(source_file(attempt, "scoped-cleanup.json"))
                 == {"containers": [], "networks": [], "volumes": []},
                 "The finalized native original does not corroborate the held independent reconstruction")
    clock = graph.inflight._time
    steps = result["step_results"]
    graph.expect(tuple(row["step_name"] for row in steps) == PHASES and result["exception_info"] is None
                 and result["reward_valid"] is True and result["verifier_result"]["rewards"] == {"reward": 0, "transport_diagnostic": 1}
                 and all(row["exception_info"] is None and row["verifier_result"]["rewards"] == {"reward": 0, "transport_diagnostic": 1}
                         for row in steps)
                 and clock(steps[-1]["verifier"]["started_at"]) <= clock(declared["started_at_utc"])
                 <= clock(live["finished_at_utc"]) <= clock(steps[-1]["verifier"]["finished_at"]) <= clock(result["finished_at"]),
                 "Native phase completion and the pre-verifier replay interval do not agree")
    for ordinal, phase in enumerate(PHASES, 1):
        phase_root = native.parent / "steps" / phase / "verifier"
        completion = graph.read(source_file(phase_root, "completion.json"))
        reward = graph.read(source_file(phase_root, "reward.json"))
        graph.expect(completion == {"phase_ordinal": ordinal, "verifier_exit_code": 0, "transport_valid": True, "task_grade_valid": False}
                     and reward == steps[ordinal - 1]["verifier_result"]["rewards"], "Native phase archive and transport status disagree")
    seals, _ = graph.original_sources(seed, native.parent, attempt / "runner")
    observed = graph.graph_observation(scoped, seed, agent)
    original_boundary = graph.read(source_file(attempt, "runner/observation.json"))["ordinary_boundary"]
    graph.expect(all(live[key] == value for key, value in observed.items())
                 and original_boundary["ordinary_container_id"] not in observed["protected_roles"].values(),
                 "The independent topology or graph result changed")
    graph_raw = graph.read(held(observed["native_graph_report"]))
    _, _, _, templates, fixture, source_rows, _, _ = graph.frozen_inputs(frozen["case_pin"])
    evidence = scoped / "native-evidence"
    audit_history(evidence, graph_raw, source_rows)
    if agent == "oracle":
        outcome = readback_oracle(evidence, graph_raw, templates, seals) | readback_worker(
            evidence, graph_raw, observed["protected_roles"].values(), declared["started_at_utc"], live["finished_at_utc"],
        )
    else:
        outcome = readback_nop(evidence, source_rows) | readback_unchanged(
            attempt, native, report, seed, seed_path, original_boundary["ordinary_container_id"], fixture,
            steps[-1]["verifier"]["started_at"], declared["started_at_utc"],
        )
    return {"format": "researchlab-m14-live-protected-graph-readback-v1", "agent": agent, "task_checksum": result["task_checksum"],
            "task_lock_digest": seed["task_lock_digest"], "original_trial_id": result["id"], "replay_scope_id": seed["reconstruction_scope_id"],
            "native_original": portable(native), "detached_qualification": portable(outer), "live_seed": portable(seed_path),
            "native_graph_qualification": portable(held(observed["native_graph_report"])), "finalized_original_binding": portable(binding),
            "raw_graph_evidence_file_count": len(graph_raw["retained_proofs"]), "historical_population_per_boundary": len(source_rows),
            "reconstructed_role_count": len(observed["protected_roles"]), "independently_reproduced": outcome,
            "native_original_transport_only": True, "native_phase_one_sentinel": steps[0]["verifier_result"]["rewards"]["reward"],
            "raw_native_rewards": result["verifier_result"]["rewards"], "original_cleanup": report["scoped_cleanup"],
            "reconstruction_cleanup": graph_raw["scoped_cleanup"],
            "accepted_task_grade": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--report-sha", required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    arguments = parser.parse_args()
    print(_write_record(arguments.output, audit(arguments.attempt, arguments.report_sha)))


if __name__ == "__main__":
    main()
