"""Run the exact R9 protected graph from a live original, then bind its closure."""

from datetime import UTC, datetime
from pathlib import Path
import shutil
from types import SimpleNamespace

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES
from qualification.v2 import researchlab_inflight_replay as inflight
from qualification.v2.researchlab_original_grading import NOTICE
from qualification.v2.researchlab_r9_publications import _original_crosscheck

from graph_handoff_contract import SOURCE_FIELDS, encode, hash_bytes
from graph_history import BOUNDARIES, frozen_sources
from protocol import frozen_files, read_json, replacements
from qualify import bind, expect, read_case
import run_r9_fresh_origin as fixed
from run_r9_graph import read, retain
from run_r9_graph_history import READINESS, READINESS_SHA, history_plan, run as run_history
from run_r9_graph_nop import run as run_nop


ROOT = fixed.ROOT
HERE = Path(__file__).resolve()
INPUT = "inflight-graph-launch.json"
OUTPUT = "inflight-graph-observation.json"
GRAPH_REPORT = {"oracle": "native-history-qualification.json", "nop": "native-nop-reconstruction.json"}


def frozen_inputs(case_pin):
    renderer = fixed._stage()
    assembly_path = source_file(fixed.TASK, "native-assembly.json")
    paths = (assembly_path, fixed.REPLAY, fixed.PUBLICATION, READINESS)
    expected = (renderer.ASSEMBLY_SHA, renderer.REPLAY_PLAN_SHA, renderer.PUBLICATION_PLAN_SHA, READINESS_SHA)
    expect(tuple(sha256_file(path) for path in paths) == expected, "The frozen reconstruction references changed")
    assembly, reference, publication, readiness = map(read, paths)
    expect(case_pin in assembly["approved_repair"]["case_pins"] and case_pin["world_seed"] == fixed.SEED,
           "The live graph supports the approved R9 flagship world")
    case, = [row for row in publication["world_cases"] if row["seed"] == fixed.SEED]
    templates = source_file(ROOT, case["private_expected_templates"]["path"])
    expect(sha256_file(templates) == case["private_expected_templates"]["sha256"]
           and case_pin["source_files"] == assembly["source_files"] == case["source_files"],
           "The frozen publication design identifies different source inputs")
    fixture = read_case(fixed.WORLDS, case_pin)
    sources, _, _, expectation_ref = fixture
    source_rows = frozen_sources(read_json(sources["history.json"]))
    projection = canonical_digest([read_json(sources["world-records.json"]), read_json(sources["history.json"])["tracking_runs"]])
    expect(projection == readiness["snapshot_digests"]["evaluation-history"]
           and expectation_ref == bind(source_file(ROOT, case["independent_expectations"]["path"])),
           "The protected historical population or independent expectations changed")
    tracker = assembly["tracking_runtime"]
    postgres, = [ref for ref in assembly["base_image_references"] if ref.startswith("postgres@sha256:")]
    images = {"tracker_image": {"reference": tracker["image"], "id": tracker["image_id"], "mlflow": tracker["version"]},
              "postgres_image": postgres}
    return assembly, reference, case, read(templates)["workflow"], fixture, source_rows, projection, images


def original_sources(seed, trial, runner):
    """Reopen the sealed phases without needing a verifier result."""
    seals = []
    previous = None
    for phase in PHASES:
        anchor = seed["phase_sources"][phase]
        root = trial / "steps" / phase
        manifest = source_file(root, "artifacts/manifest.json")
        raw = source_file(root, f"artifacts/evidence/{phase}.json")
        direct = source_file(runner, phase + ".json")
        checked = read(raw)
        expect(inflight._sha(manifest) == anchor["manifest_sha256"]
               and inflight._sha(raw) == inflight._sha(direct) == anchor["phase_seal_sha256"]
               and checked["phase_id"] == phase and checked["previous_seal_digest"] == previous
               and checked["candidate_digest"] == seed["candidate_digest"],
               "The original protected archive changed since live enrollment")
        previous = anchor["phase_seal_sha256"]
        seals.append(checked)
    raw_notice = source_file(trial, f"steps/{FINAL}/{NOTICE}").read_bytes()
    expect(seals[0]["triggered_notice_digest"] is None
           and seals[1]["triggered_notice_digest"] == seed["notice_digest"] == hash_bytes(raw_notice),
           "The exact original notice differs from the protected phase envelopes")
    return seals, raw_notice


def admit_source(enrollment, seed_path, case_pin):
    seed = read(seed_path)
    identity = enrollment.identity
    native = enrollment.trial / "result.json"
    expect(enrollment.seed_sha256 == inflight._sha(seed_path) and seed["final_verifier_pending"] is True
           and seed["accepted_native_task_grade"] is None and not native.exists() and not native.is_symlink()
           and seed["original_trial_id"] == identity.trial_id and seed["original_trial_name"] == enrollment.trial.name
           and seed["task_checksum"] == identity.coverage.task_checksum and seed["task_lock_digest"] == identity.coverage.source_lock_digest
           and seed["world_digest"] == identity.coverage.world_digest == case_pin["world_input_digest"]
           and seed["candidate_digest"] == identity.candidate_digest and seed["notice_digest"] == identity.notice_digest
           and seed["original_trial_id"].replace("-", "") != seed["reconstruction_scope_id"],
           "The reconstruction requires an exact, still-live original")
    return seed


def stage_oracle(attempt, enrollment, seed, seed_path, case_pin, inputs, bundle):
    assembly, reference, case, templates, fixture, source_rows, _, images = inputs
    seals, _ = original_sources(seed, enrollment.trial, enrollment.history.host)
    expect(all(role["authoritative_source_digests"] == case["source_files"] for seal in seals for role in seal["protected_roles"].values()),
           "The live original protected roles use foreign source versions")
    actual = _original_crosscheck(templates, seals)
    expect(all(actual[row["job_id"]]["tracking_run_id"] != row["observed_original_r9"]["tracking_run_id"] for row in case["jobs"]),
           "The live original reused a historical tracking identity")
    approved = assembly["approved_repair"]
    base = frozen_files(fixed.WORKER / "starter")
    editable = approved["policy"]["editable_files"]
    applied = {path: hash_bytes(raw) for path, raw in replacements(bundle, base, editable).items()}
    expected_artifact = hash_bytes(encode(fixture[1]))
    expect(hash_bytes(bundle) == reference["bundle_digest"] and applied == reference["applied_files"]
           and actual["02-evaluate-fixtures"]["artifact_digest"] == expected_artifact,
           "The scoped Oracle supplied different repair bytes or scientific output")
    live_plan = {"format": "researchlab-live-worker-plan-v1", "inflight_seed": bind(seed_path),
                 "task_checksum": seed["task_checksum"].removeprefix("sha256:"), "task_lock_digest": seed["task_lock_digest"],
                 "original_trial_id": seed["original_trial_id"], "applied_files": applied, "bundle_digest": hash_bytes(bundle),
                 "planned_cases": [{"seed": fixed.SEED, "science_source_digest": case_pin["world_input_digest"],
                                    "source_digests": case_pin["source_files"], "scientific_artifact_digest": expected_artifact}],
                 **images}
    prepared = live_plan, bundle, base, editable, approved, [(case_pin, fixture)]
    scope = seed["reconstruction_scope_id"]
    graph = attempt / "graph"
    stock = fixed._stage().stage(fixed.TASK, fixed.WORLDS, fixed.REPLAY, fixed.PUBLICATION, graph, fixed.SEED, scope)
    pins = stock["graph_identity"] | {"original_trial_id": seed["original_trial_id"],
                                     "task_checksum": live_plan["task_checksum"], "task_lock_digest": live_plan["task_lock_digest"]}
    expect(set(pins) == SOURCE_FIELDS and pins["world_input_digest"] == seed["world_digest"]
           and pins["candidate_digest"] == seed["candidate_digest"]
           and pins["expected_artifact_sha256"] == expected_artifact, "The rendered graph differs from its live identity")
    (graph / "environment/runtime/reconstruction-source.json").write_bytes(encode(pins))
    worker_plan = attempt / "live-worker-plan.json"
    retain(worker_plan, live_plan)
    manifest = graph / "reconstructed-stage.json"
    files = {name: checksum for name, checksum in inventory(graph).items() if name != manifest.name}
    manifest.write_bytes(encode(stock | {"graph_identity": pins, "files": files, "inflight_seed": bind(seed_path),
                                        "replay_plan_sha256": sha256_file(worker_plan)}))
    args = SimpleNamespace(output=attempt, seed=fixed.SEED, worker=fixed.WORKER, replay=worker_plan, publication=fixed.PUBLICATION)
    plan, checked_rows, _ = history_plan(prepared, args)
    expect(checked_rows == source_rows, "The reconstructed history plan changed the frozen source roster")
    retain(attempt / "history-launch-plan.json", plan)
    refreshed = case | {"jobs": [row | {"observed_original_r9": actual[row["job_id"]]} for row in case["jobs"]]}
    retain(attempt / "live-publication-case.json", refreshed)
    return args, prepared, plan, source_rows, refreshed


def stage_nop(attempt, enrollment, seed, seed_path, inputs):
    assembly, _, case, _, fixture, source_rows, projection, images = inputs
    seals, notice = original_sources(seed, enrollment.trial, enrollment.history.host)
    expect(all(not role["events"] and role["authoritative_source_digests"] == case["source_files"]
               for seal in seals for role in seal["protected_roles"].values()), "The original nop has protected work or foreign sources")
    expect(inventory(fixed.TASK) == assembly["files"] | {"native-assembly.json": sha256_file(fixed.TASK / "native-assembly.json")},
           "The exact original task package changed")
    shutil.copytree(fixed.TASK / "environment", attempt / "graph/environment")
    identity = {"original_nop_trial_id": seed["original_trial_id"], "task_checksum": seed["task_checksum"].removeprefix("sha256:"),
                "task_lock_digest": seed["task_lock_digest"], "world_seed": fixed.SEED, "world_digest": seed["world_digest"],
                "candidate_digest": seed["candidate_digest"], "rubric_digest": seed["rubric_digest"],
                "reconstruction_scope_id": seed["reconstruction_scope_id"],
                "evidence_observer_digest": canonical_digest([bind(path) for path in trusted_sources()])}
    plan = {"format": "researchlab-live-noop-reconstruction-plan-v1", "identity": identity, "inflight_seed": bind(seed_path),
            "independent_expectations": fixture[3], "graph_inventory": inventory(attempt / "graph"),
            "historical_source_digest": projection, "expected_history_count": len(source_rows),
            "expected_notice_sha256": seed["notice_digest"], "expected_derived_insert_count": 0,
            "instructions": {phase: bind(source_file(fixed.TASK, f"steps/{phase}/instruction.md")) for phase in PHASES},
            **images}
    retain(attempt / "nop-launch-plan.json", plan)
    return SimpleNamespace(output=attempt), {"case": case, "notice": notice, "source_rows": source_rows}, plan


def trusted_sources():
    folder = fixed.HERE
    names = ("run_r9_graph.py", "run_r9_graph_history.py", "run_r9_graph_nop.py", "graph_native_runtime.py", "graph_history.py",
             "graph_handoff.py", "graph_handoff_contract.py")
    return (HERE, *(folder / name for name in names), folder.parent / "reconstructed-workflow/stage.py")


def graph_observation(attempt, seed, agent):
    report_path = source_file(attempt, GRAPH_REPORT[agent])
    report = read(report_path)
    root = attempt / "native-evidence"
    topology = read(source_file(root, "live-topology.json"))
    scope = report["scope"] if agent == "oracle" else report["identity"]
    key = "replay_scope_id" if agent == "oracle" else "reconstruction_scope_id"
    original_key = "original_trial_id" if agent == "oracle" else "original_nop_trial_id"
    if agent == "oracle":
        expect(report["tracking_run_count"] == 7 and report["phase_count"] == len(PHASES), "The positive graph did not complete all frozen jobs")
    else:
        expect(tuple(row["phase_id"] for row in report["phase_observations"]) == PHASES
               and all(row["derived_sql_insert_count"] == 0 for row in report["phase_observations"]),
               "The nop graph did not retain two exact no-work closures")
    expect(scope[key] == seed["reconstruction_scope_id"] and scope[original_key] == seed["original_trial_id"]
           and scope["task_checksum"] == seed["task_checksum"].removeprefix("sha256:")
           and scope["task_lock_digest"] == seed["task_lock_digest"]
           and topology["project"] == "researchlab-r9-" + seed["reconstruction_scope_id"] != seed["original_project"]
           and set(topology["role_ids"].values()).isdisjoint(seed["protected_role_ids"].values())
           and tuple(row["boundary"] for row in report["historical_snapshots"]) == BOUNDARIES
           and report["accepted_task_grade"] is None and report["benchmark_vectors"] is None
           and report["retained_proofs"] == inventory(root)
           and report["scoped_cleanup"] == read(source_file(root, "scoped-cleanup.json")) == {"containers": [], "networks": [], "volumes": []},
           "The reconstructed graph does not establish independent protected custody and teardown")
    return {"native_graph_report": bind(report_path), "protected_roles": topology["role_ids"], "reconstruction_project": topology["project"]}


def execute(attempt, enrollment, case_pin, agent, bundle):
    seed_path = source_file(enrollment.output, "inflight-replay-seed.json")
    seed = admit_source(enrollment, seed_path, case_pin)
    expect(agent in GRAPH_REPORT and (agent != "nop" or bundle is None), "The no-work graph has no worker intake")
    inputs = frozen_inputs(case_pin)
    attempt.mkdir(exist_ok=False)
    start = datetime.now(UTC)
    retain(attempt / INPUT, {"format": "researchlab-live-protected-reconstruction-launch-v1", "agent": agent, "seed": bind(seed_path),
                             "scope": seed["reconstruction_scope_id"], "original_trial_id": seed["original_trial_id"],
                             "started_at_utc": start.isoformat(), "trusted_sources": [bind(path) for path in trusted_sources()]})
    if agent == "oracle":
        run_history(*stage_oracle(attempt, enrollment, seed, seed_path, case_pin, inputs, bundle))
    else:
        run_nop(*stage_nop(attempt, enrollment, seed, seed_path, inputs))
    admit_source(enrollment, seed_path, case_pin)
    observation = graph_observation(attempt, seed, agent)
    retain(attempt / OUTPUT, {"format": "researchlab-live-protected-reconstruction-observation-v1", "seed": bind(seed_path),
                             "launch": bind(attempt / INPUT), **observation, "finished_at_utc": datetime.now(UTC).isoformat(),
                             "accepted_task_grade": None})
    return bind(attempt / OUTPUT)


def finalize(attempt, enrollment, native, native_transport, original_cleanup, agent):
    seed_path = source_file(enrollment.output, "inflight-replay-seed.json")
    seed = read(seed_path)
    observation = source_file(attempt, OUTPUT)
    graph = read(observation)
    launch = source_file(attempt, INPUT)
    declared = read(launch)
    original = read(native)
    final = original["step_results"][-1]
    moment = inflight._time
    expect(enrollment.seed_sha256 == inflight._sha(seed_path) and graph["seed"] == declared["seed"] == bind(seed_path)
           and graph["launch"] == bind(launch) and declared["agent"] == agent == original["agent_info"]["name"]
           and native == source_file(enrollment.trial, "result.json") and original["id"] == seed["original_trial_id"]
           and original["task_checksum"] == seed["task_checksum"].removeprefix("sha256:")
           and read(source_file(native.parent, "lock.json"))["task"]["digest"] == seed["task_lock_digest"]
           and original["exception_info"] is None and tuple(row["step_name"] for row in original["step_results"]) == PHASES
           and all(row["exception_info"] is None and row["verifier_result"] is not None for row in original["step_results"])
           and moment(final["verifier"]["started_at"]) <= moment(declared["started_at_utc"])
           <= moment(graph["finished_at_utc"]) <= moment(final["verifier"]["finished_at"]) <= moment(original["finished_at"])
           and native_transport["accepted_task_grade"] is None
           and original_cleanup == {"containers": [], "networks": [], "volumes": []},
           "The final original does not corroborate the live reconstruction interval and scope")
    original_sources(seed, native.parent, enrollment.history.host)
    expect(all(graph[name] == value for name, value in graph_observation(attempt, seed, agent).items()),
           "The retained protected reconstruction changed after the verifier hook")
    result = attempt / "finalized-original-binding.json"
    retain(result, {"format": "researchlab-live-graph-finalized-original-binding-v1", "agent": agent,
                    "native_original": bind(native), "original_trial_id": seed["original_trial_id"],
                    "reconstruction_scope_id": seed["reconstruction_scope_id"], "graph_observation": bind(observation),
                    "original_scope_cleanup": original_cleanup, "accepted_task_grade": None, "benchmark_vectors": None})
    return bind(result)
