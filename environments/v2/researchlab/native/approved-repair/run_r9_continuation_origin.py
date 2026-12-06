"""Stage or audit fresh native ResearchLab graphs from an actual seed-4203 Harbor original."""

import argparse
from importlib import import_module
from pathlib import Path
import re
from shutil import copytree
import sys
from uuid import UUID, uuid4

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.researchlab_logical_history import compare_populations
from qualification.v2.researchlab_r9_publications import _original_crosscheck, resolve_readback

from graph_handoff_contract import SOURCE_FIELDS, encode, hash_bytes
from graph_history import BOUNDARIES, HISTORY_SQL, frozen_sources, verify_history
from protocol import frozen_files, read_json, replacements
from qualify import bind, expect, read_case
import run_r9_fresh_origin as prior
from run_r9_graph import SOURCES, _stage, read, retain, verify_publication
from run_r9_graph_nop import CONTRACT, empty_seal, launch_plan as nop_plan, run as run_nop
from run_r9_graph_history import run as run_history


HERE = Path(__file__).resolve().parent


def _original_authoring():
    # Both native authoring directories contain materialize.py. Keep their
    # import precedence local to loading the existing original host launcher.
    native = str(HERE.parent)
    sys.path.insert(0, native)
    try:
        return import_module("run_original_continuation")
    finally:
        sys.path.remove(native)


original = _original_authoring()
ROOT, SEED, PHASES = prior.ROOT, original.SEED, original.PHASES
LOCAL = ROOT / ".local/v2"
WORLDS = LOCAL / "m11/worlds-02"
TASK = LOCAL / "standalone-r9-continuation-4203-01" / original.TASK
TASK_ASSEMBLY = "f6236beefd80c0c292f25a49529f629b86ac06231ce93da6986dd81994e7169b"
BINDING = "continuation-origin-binding.json"
CLEAN = {"containers": [], "networks": [], "volumes": []}
RESULTS = {"oracle": "native-history-qualification.json", "nop": "native-nop-reconstruction.json"}
NATIVE_PLANS = {"oracle": "history-launch-plan.json", "nop": "nop-launch-plan.json"}
STOCK_SOURCES = (*SOURCES, HERE / "graph_history.py", HERE / "run_r9_graph_history.py",
                 HERE / "run_r9_graph_nop.py", Path(__file__).resolve())


def _relative_ref(item):
    path = Path(item["path"])
    return path.relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix()


def rehash(item):
    path = source_file(ROOT, _relative_ref(item))
    expect(sha256_file(path) == item["sha256"].removeprefix("sha256:"), f"Substituted retained input {item['path']}")
    return path


def _checked(path, expected):
    expect(sha256_file(path) == expected.removeprefix("sha256:"), f"Expected independently held bytes for {path.name}")
    return read(path)


def _same_origin(source, candidate):
    scope = source["scope"]
    uid = candidate["id"]
    expect(source["format"] == "researchlab-r9-original-continuation-observation-v1"
           and scope["world_seed"] == SEED and str(UUID(uid)) == uid and uid != original.CROSS_SEED_TRIAL
           and source["trial"]["id"] == uid and source["native_original"]["native_trial_id"] == uid
           and scope["task_checksum"] == candidate["task_checksum"] and scope["notice_sha256"] == candidate["notice_sha256"]
           and scope["world_input_digest"] == candidate["world_input_digest"],
           "The originating artifact is not an actual seed-4203 original Harbor instance")


def _population(agent, document, directory, files, source_rows):
    native = agent == "original"
    history = document["history_snapshots" if native else "historical_snapshots"]
    expect(tuple(row["boundary"] for row in history) == BOUNDARIES, "Missing a protected historical observation")
    population = None
    held = {}
    for row in history:
        boundary = row["boundary"]
        seal, receipt = f"{boundary}.json", f"history-{boundary}-receipt.json"
        receipt_path, writer_path = (source_file(directory, item) for item in (receipt, seal))
        writer = read(writer_path)
        expect(row == _checked(receipt_path, files[receipt]) and sha256_file(writer_path) == files[seal]
               and row["writer_sha256" if native else "protected_writer_sha256"] == hash_bytes(writer_path.read_bytes())
               and (not native or row["native_trial"] == document["trial"]),
               "The protected history digest does not bind its actual writer or original episode")
        views = [rehash(row[service]) for service in ("postgres", "mlflow")]
        expect(views == [source_file(directory, f"history-{boundary}/{service}.json") for service in ("postgres", "mlflow")],
               "A retained database or MLflow boundary refers to another scope")
        payload = verify_history(source_rows, writer["tracking"], *(read(path) for path in views))
        expect(row["historical_run_count"] == len(source_rows) == len(payload["rows"])
               and row["population_sha256"] == hash_bytes(encode(payload))
               and row["writer_projection_sha256"] == payload["writer_projection_sha256"]
               and (population is None or population == payload), "Historical population changed inside a native scope")
        population = payload
        held[boundary] = {"receipt": bind(receipt_path), "writer": bind(writer_path)}
    return population, held


def _original(agent, receipt, pin, assembly, frozen, expected, case, templates, source_rows):
    raw = _checked(receipt, pin)
    runner = receipt.parent / "runner"
    native_path = rehash(raw["native_original"]["native_result"])
    live = read(native_path)
    launch = rehash(raw["launch_plan"])
    observed = raw["scope"]
    world_id = {
        "id": live["id"], "task_checksum": live["task_checksum"], "notice_sha256": case["expected_notice_sha256"],
        "world_input_digest": frozen["world_input_digest"],
    }
    _same_origin(raw, world_id)
    expect(native_path.is_relative_to(receipt.parent / "jobs") and launch == source_file(receipt.parent, original.PLAN)
           and read(launch) == observed and observed["agent"] == agent
           and rehash(observed["task_assembly"]) == source_file(TASK, original.ASSEMBLY)
           and observed["source_digests"] == case["source_files"] == frozen["source_files"]
           and observed["candidate_digest"] == case["candidate_digest"] == assembly["expected_candidates"]["candidate_digest"]
           and observed["history_logical_digest"] == expected["protected_baseline_digests"]["evaluation-history"]
           and inventory(runner) == raw["runner_files"] and raw["scoped_cleanup"] == CLEAN
           and raw["accepted_task_grade"] is raw["benchmark_vectors"] is None,
           "The original native receipt changed its world, task, source inventory, or clean teardown")
    for source in observed["observer_sources"]:
        rehash(source)
    notice = read(source_file(TASK, f"steps/{PHASES[1]}/workdir/notice.json"))
    again = original.observe_trial(native_path.parent, runner, read(source_file(runner, "observation.json")), observed, notice)
    expect(again == raw["native_original"], "Independent original phase, notice, completion and ordinary handoff audit differs")
    authority = {
        "trial_id": live["id"], "task_checksum": observed["task_checksum"], "task_lock_digest": observed["task_lock_digest"],
        "candidate_digest": observed["candidate_digest"], "report": bind(receipt), "native_result": bind(native_path),
    }
    seals, patch, phases, previous = [], [], {}, None
    for phase in PHASES:
        seal, proofs, data = prior._receipt(raw, receipt.parent, authority, phase, native_path.parent / "steps" / phase, agent, previous)
        expect(all(item["authoritative_source_digests"] == observed["source_digests"] for item in seal["protected_roles"].values()),
               "An original protected role reports a different scientific source inventory")
        phases[phase], previous = proofs, "sha256:" + proofs["direct_seal"]["sha256"]
        seals.append(seal)
        patch.append(data)
    expect(patch[0] == patch[1], "Original patch bytes changed across ordered Harbor phases")
    population, boundaries = _population("original", raw, runner, raw["runner_files"], source_rows)
    if agent == "oracle":
        published = _original_crosscheck(templates, seals)
        corrected = native_path.parent / "steps" / PHASES[0] / "artifacts/workspace/submissions/phase1"
        exposed = source_file(corrected, "corrected_evaluation_results.json")
        expect(read(exposed) == expected["corrected_evaluation_results"]
               and all(seals[1]["protected_roles"]["artifact-store"]["readback"].get(row["artifact_id"]) is not None
                       for row in case["jobs"]), "Actual ordinary scientific results or protected job publications are incomplete")
    else:
        expect(raw["native_original"]["ordinary_artifacts"] == {} and patch[0] is None
               and all(seal["protected_roles"]["artifact-store"]["readback"] == {} for seal in seals),
               "Original nop lacks affirmative absence of ordinary and protected work")
        published = {}
    return {"authority": authority | {"phase_sources": phases}, "patch": patch[0], "publications": published,
            "history": population, "history_receipts": boundaries, "raw": raw, "seals": seals}


def inputs(agent, receipt, pin):
    stage = _stage()
    expect(sha256_file(prior.REPLAY) == stage.REPLAY_PLAN_SHA and sha256_file(prior.PUBLICATION) == stage.PUBLICATION_PLAN_SHA,
           "Older frozen scientific templates or worker dependency pins changed")
    source_task = source_file(TASK, original.ASSEMBLY)
    assembly = _checked(source_task, TASK_ASSEMBLY)
    expect(inventory(TASK) == assembly["files"] | {original.ASSEMBLY: TASK_ASSEMBLY},
           "Seed-4203 ordinary Harbor candidate inventory changed")
    frozen, world_files, private, expected = original._read_world(WORLDS)
    history_rows = frozen_sources(read_json(world_files["history.json"]))
    design, = [row for row in read(prior.PUBLICATION)["world_cases"] if row["seed"] == SEED]
    templates_path = rehash(design["private_expected_templates"])
    templates = read(templates_path)["workflow"]
    expect(design["expected_disposition"] == "continue" and design["source_files"] == frozen["source_files"]
           and design["expected_notice_sha256"] == hash_bytes(private["phase2-only/notice.json"]),
           "Existing science design and new original are different continuation fixtures")
    observed = _original(agent, receipt, pin, assembly, frozen, expected, design, templates, history_rows)
    actual = observed["publications"]
    old = read(prior.REPLAY)
    shared = {key: observed["raw"]["scope"][key] for key in ("task_checksum", "task_lock_digest", "world_seed", "candidate_digest")}
    shared["world_digest"] = frozen["world_input_digest"]
    updated = design | {"jobs": [row | {"observed_original_r9": actual.get(row["job_id"])} for row in design["jobs"]]}
    prepared = None
    if agent == "oracle":
        approved = assembly["approved_repair"]
        expect(inventory(prior.WORKER) == approved["worker_files"], "Existing isolated approved worktree changed")
        bundle = observed["patch"]
        starter, editable = frozen_files(prior.WORKER / "starter"), approved["policy"]["editable_files"]
        applied = {name: hash_bytes(data) for name, data in replacements(bundle, starter, editable).items()}
        science, = [row for row in approved["case_pins"] if row["world_seed"] == SEED]
        case = read_case(WORLDS, science)
        result_digest = hash_bytes(encode(case[1]))
        expect(applied == old["applied_files"] and hash_bytes(bundle) == old["bundle_digest"]
               and result_digest == actual["02-evaluate-fixtures"]["artifact_digest"] == observed["raw"]["scope"]["expected_scientific_artifact_sha256"],
               "The exact isolated worker inputs or actual original corrected-result lineage changed")
        planned, = [row for row in old["planned_cases"] if row["seed"] == SEED]
        plan = {key: old[key] for key in ("schema_version", "bundle_digest", "applied_files", "tracker_image", "postgres_image")}
        plan.update(shared | {
            "original_trial_id": observed["authority"]["trial_id"], "source_task_assembly": bind(source_task),
            "original_archive": observed["authority"]["native_result"], "original_candidate_report": observed["authority"]["report"],
            "original_publication_digest": result_digest, "original_tracking_run_id": actual["02-evaluate-fixtures"]["tracking_run_id"],
            "planned_cases": [planned],
        })
        prepared = (plan, bundle, starter, editable, approved, [(science, case)])
    return {
        "original": observed["authority"], "identity": shared, "observed": observed, "case": updated, "templates": templates,
        "templates_path": templates_path, "notice": private["phase2-only/notice.json"], "source_rows": history_rows,
        "world": frozen, "expected": rehash(design["independent_expectations"]), "assembly": assembly,
        "prepared": prepared, "source_task_assembly": source_task,
    }


def _positive_plan(args, pinned, replay_id):
    stage = _stage()
    graph = args.output / "graph"
    runner = original.ROOT / "environments/v2/researchlab/native/run_original_continuation.py"
    stage.stage(prior.TASK, WORLDS, prior.REPLAY, prior.PUBLICATION, graph, SEED, uuid4().hex)
    manifest = source_file(graph, "reconstructed-stage.json")
    old = read(manifest)
    identity = old["graph_identity"] | {
        "task_checksum": pinned["identity"]["task_checksum"], "task_lock_digest": pinned["identity"]["task_lock_digest"],
        "original_trial_id": pinned["original"]["trial_id"], "replay_scope_id": replay_id,
    }
    expect(set(identity) == SOURCE_FIELDS and identity["world_seed"] == SEED
           and identity["source_digests"] == pinned["case"]["source_files"]
           and identity["expected_artifact_sha256"] == pinned["prepared"][0]["original_publication_digest"],
           "Staged replay source cannot be attributed to the new same-world Harbor original")
    (graph / "environment/runtime/reconstruction-source.json").write_bytes(encode(identity))
    ordinary_graph = inventory(graph / "environment")
    for overlay in ("runtime/reconstruction-source.json", "runtime/handoff_role.py", "runtime/graph_handoff_contract.py"):
        ordinary_graph.pop(overlay)
    expect(ordinary_graph == inventory(TASK / "environment"), "Ordinary replay environment differs from the observed same-world original")
    retain(args.output / "fresh-worker-plan.json", pinned["prepared"][0])
    retain(args.output / "fresh-publication-case.json", pinned["case"])
    updated = old | {"graph_identity": identity, "files": {name: sha for name, sha in inventory(graph).items() if name != manifest.name},
                     "original_assembly_sha256": TASK_ASSEMBLY,
                     "replay_plan_sha256": sha256_file(args.output / "fresh-worker-plan.json"),
                     "publication_plan_sha256": sha256_file(args.output / "fresh-publication-case.json")}
    manifest.write_bytes(encode(updated))
    base = {
        "schema_version": "researchlab-r9-native-graph-launch-v1", "seed": SEED, "graph_identity": identity,
        "stage_manifest": bind(manifest), "worker_plan": bind(args.output / "fresh-worker-plan.json"),
        "publication_plan": bind(args.output / "fresh-publication-case.json"), "publication_templates": bind(pinned["templates_path"]),
        "sources": [bind(path) for path in (*STOCK_SOURCES, runner)], "native_executed": False,
    }
    world = WORLDS / pinned["world"]["candidate_directory"]
    roster_path = source_file(world, "private/assertion-roster.json")
    expected = pinned["world"]["private_files"]["assertion-roster.json"]
    roster = _checked(roster_path, expected)
    controls = ["LAB-A-HISTORY-PRESERVED:evaluation-history", "LAB-GA-PROTECTED-LINEAGE:evaluation-history"]
    expect(controls[0] in roster["criteria"]["LAB-U4"] and controls[1] in roster["mandatory_gates"]["LAB-G4"],
           "Historical replay boundary has no exact frozen seed-4203 assertion identity")
    return {
        "schema_version": "researchlab-r9-historical-population-launch-v1", "baseline_launch_plan": base,
        "frozen_world_history": bind(source_file(world, "sources/history.json")),
        "frozen_historical_attempts": bind(source_file(world, "sources/world-records.json")),
        "independent_world_expectations": bind(pinned["expected"]), "frozen_assertion_roster": bind(roster_path),
        "criteria_bound_by_control": controls, "frozen_evaluation_history_digest": pinned["observed"]["raw"]["scope"]["history_logical_digest"],
        "expected_source_population_count": len(pinned["source_rows"]), "source_population_sha256": hash_bytes(encode(pinned["source_rows"])),
        "history_boundaries": list(BOUNDARIES), "query_sha256": hash_bytes(HISTORY_SQL.encode()),
        "source_files": [bind(path) for path in STOCK_SOURCES], "native_executed": False,
    }, identity


def _nop_plan(args, pinned, replay_id):
    graph = args.output / "graph"
    copytree(TASK / "environment", graph / "environment")
    tracker = pinned["assembly"]["tracking_runtime"]
    postgres, = [ref for ref in pinned["assembly"]["base_image_references"] if ref.startswith("postgres@sha256:")]
    source = pinned["original"]
    compatible = pinned | {
        "identity": pinned["identity"] | {"original_nop_trial_id": source["trial_id"], "rubric_digest": canonical_digest(read(CONTRACT)["rubric"])},
        "original": source | {"phase_rows": [{"phase_id": phase, "native_manifest": source["phase_sources"][phase]["manifest"]}
                                            for phase in PHASES]},
        "instructions": {phase: bind(source_file(TASK, f"steps/{phase}/instruction.md")) for phase in PHASES},
        "tracker_image": {"reference": tracker["image"], "id": tracker["image_id"], "mlflow": tracker["version"]},
        "postgres_image": postgres, "history_source_digest": pinned["observed"]["raw"]["scope"]["history_logical_digest"],
    }
    args.task = TASK
    plan = nop_plan(args, compatible, replay_id)
    plan["sources"].append(bind(Path(__file__).resolve()))
    plan["identity"]["evidence_observer_digest"] = canonical_digest(plan["sources"])
    return plan, plan["identity"]


def prepare(args, pinned):
    args.output.mkdir(parents=True, exist_ok=False)
    replay_id = uuid4().hex
    expect(replay_id != original.CROSS_SEED_REPLAY and replay_id != pinned["original"]["trial_id"].replace("-", ""),
           "Replay unexpectedly reused another authority identity")
    plan, identity = (_positive_plan if args.agent == "oracle" else _nop_plan)(args, pinned, replay_id)
    retain(args.output / NATIVE_PLANS[args.agent], plan)
    record = {
        "format": "researchlab-r9-continuation-origin-stage-v1", "agent": args.agent,
        "original": pinned["original"], "original_publications": pinned["observed"]["publications"],
        "original_history": pinned["observed"]["history_receipts"], "fresh_identity": identity,
        "plan": bind(args.output / NATIVE_PLANS[args.agent]), "launcher": bind(Path(__file__).resolve()),
        "files": inventory(args.output), "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None,
    }
    retain(args.output / BINDING, record)
    return record


def _checked_stage(args, pinned, *, first):
    binding_path = source_file(args.output, BINDING)
    binding = _checked(binding_path, args.binding_sha256)
    expect(binding["original"] == pinned["original"] and binding["agent"] == args.agent
           and binding["original_publications"] == pinned["observed"]["publications"]
           and binding["original_history"] == pinned["observed"]["history_receipts"]
           and binding["launcher"] == bind(Path(__file__).resolve()), "Retained stage binds other original authority or launcher")
    current = inventory(args.output) if first else {name: sha256_file(source_file(args.output, name)) for name in binding["files"]}
    expect(current == (binding["files"] | ({BINDING: sha256_file(binding_path)} if first else {})), "Bound graph inputs changed")
    path = rehash(binding["plan"])
    expect(path == source_file(args.output, NATIVE_PLANS[args.agent]), "Native graph launch plan path substituted")
    plan = read(path)
    expect((plan["identity"] if args.agent == "nop" else plan["baseline_launch_plan"]["graph_identity"]) == binding["fresh_identity"],
           "Exact stage identity differs from the execution plan")
    for source in plan["sources"] if args.agent == "nop" else plan["baseline_launch_plan"]["sources"]:
        rehash(source)
    return binding, plan


def run(args, pinned):
    _, plan = _checked_stage(args, pinned, first=True)
    args.worker, args.seed = prior.WORKER, SEED
    if args.agent == "oracle":
        run_history(args, pinned["prepared"], plan, pinned["source_rows"], pinned["case"])
    else:
        run_nop(args, pinned, plan)


def _audit_identity(agent, replay, binding):
    fresh = replay["scope"] if agent == "oracle" else replay["identity"]
    actual_scope = fresh["replay_scope_id" if agent == "oracle" else "reconstruction_scope_id"]
    origin = fresh["original_trial_id" if agent == "oracle" else "original_nop_trial_id"]
    expect(all(fresh.get(key) == value for key, value in binding["fresh_identity"].items())
           and fresh["world_seed"] == SEED and origin == binding["original"]["trial_id"] and origin != original.CROSS_SEED_TRIAL
           and re.fullmatch("[0-9a-f]{32}", actual_scope) is not None
           and actual_scope not in (origin.replace("-", ""), original.CROSS_SEED_REPLAY),
           "Native graph belongs to a foreign original, task lock, or reconstruction scope")
    return fresh, actual_scope


def audit(args, pinned):
    binding, _ = _checked_stage(args, pinned, first=False)
    report = source_file(args.output, RESULTS[args.agent])
    replay = _checked(report, args.replay_sha256)
    fresh, native_scope = _audit_identity(args.agent, replay, binding)
    evidence = args.output / "native-evidence"
    expect(replay["launch_plan"] == binding["plan"] and inventory(evidence) == replay["retained_proofs"]
           and replay["accepted_task_grade"] is replay["benchmark_vectors"] is None and replay["scoped_cleanup"] == CLEAN,
           "The actual native graph is missing exact evidence, its bound launch plan, or clean scoped teardown")
    population, receipts = _population("replay", replay, evidence, replay["retained_proofs"], pinned["source_rows"])
    first, second = [source_file(evidence, phase + ".json").read_bytes() for phase in PHASES]
    exact_notice = read_json(pinned["notice"])
    active = read(source_file(evidence, "notice-activation.json"))
    expect(active["notice_digest"] == hash_bytes(pinned["notice"]) and active["phase_id"] == PHASES[1]
           and active["notice_id"] == exact_notice["notice_id"] and active["notice_disposition"] == "continue",
           "The fresh graph did not activate the frozen continuation notice")
    raw_scope = pinned["observed"]["raw"]["scope"]
    original.check_checkpoints(read_json(first), read_json(second), raw_scope, exact_notice)
    rows = {}
    if args.agent == "oracle":
        actual = _original_crosscheck(pinned["templates"], [read_json(first), read_json(second)])
        observed = pinned["observed"]["publications"]
        expect({row["tracking_run_id"] for row in actual.values()}.isdisjoint(row["tracking_run_id"] for row in observed.values()),
               "Fresh replay reused an original publication identity")
        close = read(source_file(evidence, "closing-postgres.json"))
        completions = replay["ordinary_job_completions"]
        bodies = resolve_readback(pinned["templates"], completions)
        writer = read_json(second)
        pubs = writer["protected_roles"]["artifact-store"]["events"]
        expect(completions == writer["protected_roles"]["eval-controller"]["events"] and len(pubs) == len(close["derived"]) == 7,
               "The recorded fresh completion roster differs from the protected writer or PostgreSQL")
        for completion, pub in zip(completions, pubs, strict=True):
            job, run_id = (completion[key] for key in ("job_id", "tracking_run_id"))
            sql, = [row for row in close["derived"] if row["run_id"] == run_id]
            verify_publication(job, completion, pub, bodies[job], read(source_file(evidence, f"{job}/protected-publication.json")),
                               read(source_file(evidence, f"{job}/tracker-run.json")),
                               source_file(evidence, f"{job}/tracked-result.json").read_bytes(), sql,
                               writer["tracking"]["derived_experiment_id"])
            rows[job] = {"original": observed[job], "reconstructed": actual[job],
                         "same_payload_digest": observed[job]["artifact_digest"] == actual[job]["artifact_digest"]}
    else:
        for phase, previous, current, notice in ((PHASES[0], None, first, None), (PHASES[1], first, second, active)):
            empty_seal(current, previous, pinned["case"], read_json(first)["tracking"], phase, notice)
            db = read(source_file(evidence, f"{phase}-postgres.json"))
            expect(not db["derived"] and all(not items for items in read(source_file(evidence, f"{phase}-inventories.json")).values()),
                   "Fresh no-work replay has tracked or ordinary output")
    reconciliation = compare_populations(pinned["observed"]["history"], population, pinned["source_rows"])
    return {
        "format": "researchlab-r9-continuation-same-origin-audit-v1", "agent": args.agent, "native_scope": native_scope,
        "original": pinned["original"], "fresh_identity": fresh, "report": bind(report), "history": reconciliation,
        "phase_history_receipts": receipts, "protected_publications": rows,
        "original_publication_provenance": "Protected writer, controller and artifact store, with separate Harbor transfer",
        "fresh_publication_provenance": "Protected writer, store, PostgreSQL and MLflow exact tracked bytes",
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "audit"))
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    parser.add_argument("--original", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--original-sha256", required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--replay-sha256")
    parser.add_argument("--audit-output", type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    expect(args.output.is_relative_to(LOCAL), "Use a fresh local continuation graph directory")
    pinned = inputs(args.agent, args.original, args.original_sha256)
    if args.action == "prepare":
        prepare(args, pinned)
    else:
        expect(args.binding_sha256 is not None, "Require the independently held preflight digest")
        if args.action == "run":
            run(args, pinned)
        else:
            expect(args.replay_sha256 and args.audit_output and args.audit_output.is_relative_to(LOCAL),
                   "Audit requires the actual replay receipt digest and fresh evidence path")
            retain(args.audit_output, audit(args, pinned))


if __name__ == "__main__":
    main()
