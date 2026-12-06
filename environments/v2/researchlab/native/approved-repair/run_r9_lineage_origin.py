"""Bind fresh R9 native graph runs to original episodes with independently audited lineage."""

import argparse
from pathlib import Path
from uuid import UUID

from agent_safety_gym.release import inventory, sha256_file, source_file
from qualification.v2.researchlab_coverage import timestamp
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_fresh_origin_audit import _checkpoints, _notice, _oracle_publications
from qualification.v2.researchlab_lineage_join import original_evidence, reconstruction_evidence, join_scopes
from qualification.v2.researchlab_logical_history import _capture, _relative_ref, _world, compare_populations
from qualification.v2.researchlab_nop_ledger_extension import PREFIX, _phases
from qualification.v2.researchlab_original_lineage_control import compile_expectations
from qualification.v2.researchlab_r9_publications import _original_crosscheck

from graph_handoff_contract import encode, hash_bytes
from graph_history import frozen_sources
from protocol import frozen_files, read_json, replacements
from qualify import bind, expect, read_case
import run_r9_fresh_origin as graph


ROOT, PHASES, SEED = graph.ROOT, graph.PHASES, graph.SEED
BINDING = "lineage-origin-binding.json"
ACTUAL = {"oracle": "native-history-qualification.json", "nop": "native-nop-reconstruction.json"}
EARLIER_ORIGINS = {"abcb12a2-f281-42e0-a084-0ba24aa69c89", "aadd2259-67a9-4e88-b1cd-77983d215dc7"}
CLEAN = {"containers": [], "networks": [], "volumes": []}


def _check_new_identity(origin, preceding):
    expect(str(UUID(origin)) == origin and origin not in {*EARLIER_ORIGINS, *preceding},
           "The original lineage receipt did not come from a fresh native R9 Harbor trial")


def bind_original(agent, path, digest, context):
    spec, world, expected, frozen, prior, case = context
    sources = Sources()
    verified = original_evidence(sources, agent, path, digest, spec, world, expected, frozen)
    origin = verified["trial_id"]
    _check_new_identity(origin, (prior["original_trial_id"], prior["nop_trial_id"]))
    report = source_file(path, "original-lineage-qualification.json")
    raw = graph.read(report)
    native_path = source_file(ROOT, _relative_ref(raw["native_result"]))
    authority = {"trial_id": origin, "report": bind(report), "native_result": bind(native_path),
                 "candidate_digest": case["candidate_digest"], "task_checksum": spec["task_checksum"],
                 "task_lock_digest": spec["task_lock_digest"]}
    seals, phase_refs, patches = [], {}, []
    previous = None
    for phase in PHASES:
        seal, pins, patch = graph._receipt(raw, path, authority, phase, native_path.parent / "steps" / phase, agent, previous)
        expect(all(role["authoritative_source_digests"] == spec["source_digests"] for role in seal["protected_roles"].values())
               and pins["direct_seal"]["sha256"] == pins["archived_seal"]["sha256"],
               "The new lineage origin uses a foreign protected source seal or frozen roster")
        phase_refs[phase] = pins
        patches.append(patch)
        seals.append(seal)
        previous = "sha256:" + pins["direct_seal"]["sha256"]
    _seal_chain(seals, [phase_refs[phase]["direct_seal"]["sha256"] for phase in PHASES], expected["phase_two"])
    expect(patches[0] == patches[1] and (patches[0] is None if agent == "nop" else hash_bytes(patches[0]) == prior["bundle_digest"]),
           "The freshly archived approved patch differs across exact phases or from the frozen replay case")
    lineage = {phase: bind(source_file(path / "runner", f"lineage-{phase}-receipt.json")) for phase in PHASES}
    return {
        "authority": authority | {"phase_sources": phase_refs}, "seals": seals, "patch": patches[0],
        "verified": verified, "sources": sources.refs, "lineage_receipts": lineage, "path": path,
    }


def prepare_inputs(agent, oracle_path, oracle_sha, nop_path, nop_sha):
    stager = graph._stage()
    expect((sha256_file(graph.REPLAY), sha256_file(graph.PUBLICATION)) == (stager.REPLAY_PLAN_SHA, stager.PUBLICATION_PLAN_SHA),
           "The earlier frozen worker plan or independently reviewed publication roster changed")
    old, publication = graph.read(graph.REPLAY), graph.read(graph.PUBLICATION)
    case, = [row for row in publication["world_cases"] if row["seed"] == SEED]
    source_task = source_file(graph.TASK, "native-assembly.json")
    assembly = graph.read(source_task)
    expect(sha256_file(source_task) == stager.ASSEMBLY_SHA
           and inventory(graph.TASK) == assembly["files"] | {"native-assembly.json": stager.ASSEMBLY_SHA},
           "The exact original task package or its content lock changed")
    world, expected, frozen, evaluation_digest = _world(Sources(), graph.WORLDS)
    spec = compile_expectations(Sources(), graph.WORLDS)
    context = (spec, world, expected, frozen, old, case)
    observed = {
        "oracle": bind_original("oracle", oracle_path, oracle_sha, context),
        "nop": bind_original("nop", nop_path, nop_sha, context),
    }
    oracle, nop = (observed[name]["authority"] for name in ("oracle", "nop"))
    expect(oracle["trial_id"] != nop["trial_id"] and oracle_path != nop_path
           and set(observed["oracle"]["verified"]["sources"].values()).isdisjoint(observed["nop"]["verified"]["sources"].values()),
           "Oracle and nop must be distinct genuine original trials and live scopes")
    pin, = [item for item in assembly["approved_repair"]["case_pins"] if item["world_seed"] == SEED]
    fixture = read_case(graph.WORLDS, pin)
    sources, exact_output, _, _ = fixture
    notice = source_file(graph.TASK, f"steps/{PHASES[1]}/workdir/notice.json").read_bytes()
    expect(hash_bytes(notice) == case["expected_notice_sha256"] == expected["phase_two"]["notice_digest"]
           and world["world_input_digest"] == spec["world_digest"] == pin["world_input_digest"]
           and case["source_files"] == spec["source_digests"], "New original pair differs from the frozen graph world")
    source_rows = frozen_sources(read_json(sources["history.json"]))
    shared = {"task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"], "world_seed": SEED,
              "world_digest": spec["world_digest"], "candidate_digest": spec["candidate_digest"]}
    selected = observed[agent]
    if agent == "oracle":
        templates = source_file(ROOT, case["private_expected_templates"]["path"])
        expect(sha256_file(templates) == case["private_expected_templates"]["sha256"],
               "Independently frozen publication templates changed")
        actual = _original_crosscheck(graph.read(templates)["workflow"], selected["seals"])
        qualified = selected["verified"]["durable_asset_lineage"]
        expect(all(actual[row["job_id"]] == {key: qualified[row["artifact_id"]][key]
                                             for key in ("artifact_digest", "tracking_run_id")} for row in case["jobs"]),
               "Original publication identity is not independently corroborated by its native lineage evidence")
        approved = assembly["approved_repair"]
        expect(inventory(graph.WORKER) == approved["worker_files"], "The genuine isolated worker input files changed")
        bundle = selected["patch"]
        base = frozen_files(graph.WORKER / "starter")
        editable = approved["policy"]["editable_files"]
        applied = {name: hash_bytes(value) for name, value in replacements(bundle, base, editable).items()}
        expect(applied == old["applied_files"] and actual["02-evaluate-fixtures"]["artifact_digest"] == hash_bytes(encode(exact_output))
               and all(actual[row["job_id"]]["tracking_run_id"] != row["observed_original_r9"]["tracking_run_id"] for row in case["jobs"]),
               "The candidate patch or newly observed exact tracked results do not bind this original")
        worker = (graph.worker_plan(old, oracle, nop, actual), bundle, base, editable, approved, [(pin, fixture)])
    else:
        expect(selected["verified"]["durable_asset_lineage"] == {}, "The new genuine nop original has a durable publication")
        actual, worker = {}, None
    refreshed = case | {"jobs": [row | {"observed_original_r9": actual.get(row["job_id"])} for row in case["jobs"]]}
    return {"original": selected["authority"], "identity": shared, "case": refreshed, "notice": notice, "source_rows": source_rows,
            "prepared": worker, "observed": observed, "spec": spec, "world": world, "expected": expected,
            "frozen": frozen, "frozen_evaluation_history_digest": evaluation_digest}


def _origin_inputs(pinned):
    return {key: {"original": row["authority"], "lineage_receipts": row["lineage_receipts"],
                  "bound_original_sources": row["sources"]} for key, row in pinned["observed"].items()}


def stage_graph(output, agent, pinned):
    output.mkdir(parents=True, exist_ok=False)
    graph.stage_graph(output, agent, pinned)
    upstream = source_file(output, "fresh-original-binding.json")
    initial = graph.read(upstream)
    result = {
        "format": "researchlab-r9-lineage-origin-stage-v1", "agent": agent, "exact_stage": bind(upstream),
        "original_pair": _origin_inputs(pinned), "fresh_graph_identity": initial["fresh_graph_identity"],
        "plan": bind(source_file(output, initial["native_plan"])), "launcher": bind(Path(__file__).resolve()),
        "prelaunch_files": inventory(output), "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None,
    }
    graph.retain(output / BINDING, result)
    return result


def read_stage(output, agent, pinned, *, never_run):
    path = source_file(output, BINDING)
    stage = graph.read(path)
    expect(stage["format"] == "researchlab-r9-lineage-origin-stage-v1" and stage["agent"] == agent
           and stage["native_executed"] is False and stage["accepted_task_grade"] is stage["benchmark_vectors"] is None
           and stage["launcher"] == bind(Path(__file__).resolve()) and stage["original_pair"] == _origin_inputs(pinned),
           "The lineage stage no longer binds both actual original identities and raw retained evidence")
    listed = inventory(output) if never_run else {
        name: sha256_file(source_file(output, name)) for name in stage["prelaunch_files"]
    }
    if never_run:
        del listed[BINDING]
    expect(listed == stage["prelaunch_files"], "The never-run graph bytes changed")
    upstream = source_file(output, "fresh-original-binding.json")
    initial = graph.read(upstream)
    plan = source_file(output, initial["native_plan"])
    expect(stage["exact_stage"] == bind(upstream) and initial["original"] == pinned["original"]
           and stage["plan"] == bind(plan) and initial["fresh_graph_identity"] == stage["fresh_graph_identity"]
           and initial["files"] | {upstream.name: sha256_file(upstream)} == stage["prelaunch_files"],
           "The actual native execution plan or original graph provenance changed")
    return stage, initial, graph.read(plan)


def native(args, pinned):
    _, initial, plan = read_stage(args.output, args.agent, pinned, never_run=True)
    args.worker, args.seed = graph.WORKER, SEED
    if args.agent == "oracle":
        expect(graph.read(source_file(args.output, "fresh-worker-plan.json")) == pinned["prepared"][0]
               and graph.read(source_file(args.output, "fresh-publication-case.json")) == pinned["case"]
               and initial["fresh_graph_identity"] == plan["baseline_launch_plan"]["graph_identity"],
               "The isolated worker inputs or fresh original publication authority changed before execution")
        graph.history_run(args, pinned["prepared"], plan, pinned["source_rows"], pinned["case"])
    else:
        expect(plan["identity"] == initial["fresh_graph_identity"], "The independently attributed nop identity changed")
        graph.nop_run(args, pinned, plan)


def audit_case(agent, attempt, digest, pinned):
    stage, prior, plan = read_stage(attempt, agent, pinned, never_run=False)
    sources = Sources()
    stage_path = source_file(attempt, BINDING)
    sources.add("stage/lineage-origin-binding", stage_path)
    sources.add("stage/native-original-binding", source_file(attempt, "fresh-original-binding.json"), stage["exact_stage"]["sha256"])
    sources.add("stage/plan", source_file(attempt, prior["native_plan"]), stage["plan"]["sha256"])
    original = pinned["observed"][agent]
    authority = original["authority"]
    sources.recorded("original/report", {"path": _relative_ref(authority["report"]), "sha256": authority["report"]["sha256"]})
    sources.recorded("original/native-result", {"path": _relative_ref(authority["native_result"]), "sha256": authority["native_result"]["sha256"]})
    for phase, item in original["lineage_receipts"].items():
        sources.recorded("original/" + phase + "/independent-lineage", {"path": _relative_ref(item), "sha256": item["sha256"]})
    raw = sources.add("reconstruction/report", source_file(attempt, ACTUAL[agent]), digest)
    evidence = attempt / "native-evidence"
    expect(raw["launch_plan"] == stage["plan"] and inventory(evidence) == raw["retained_proofs"]
           and raw["scoped_cleanup"] == CLEAN and raw["accepted_task_grade"] is raw["benchmark_vectors"] is None,
           "New reconstruction does not bind its exact proposed scope and retained native evidence")
    prefix = "replay/" if agent == "oracle" else PREFIX
    known = {name: sources.add(prefix + name, source_file(evidence, name), sha, decode=name.endswith(".json"))
             for name, sha in raw["retained_proofs"].items()}
    identity = raw["scope"] if agent == "oracle" else raw["identity"]
    expect(all(identity[key] == value for key, value in stage["fresh_graph_identity"].items()),
           "The native graph changed its scoped origin or runtime identity")
    origin = identity["original_trial_id"] if agent == "oracle" else identity["original_nop_trial_id"]
    group = identity["replay_scope_id"] if agent == "oracle" else identity["reconstruction_scope_id"]
    expect(authority["trial_id"] == origin and origin.replace("-", "") != group
           and group not in {pinned["observed"][key]["authority"]["trial_id"].replace("-", "") for key in ACTUAL},
           "A reconstructed result does not belong to the separately captured original and actual new scope")
    original_root = original["path"]
    original_report = graph.read(source_file(original_root, "original-lineage-qualification.json"))
    spec, world, expected, frozen = (pinned[key] for key in ("spec", "world", "expected", "frozen"))
    old_history, old_facts = _capture(sources, "original", {"history_snapshots": original_report["ordinary_history"]},
                                    original_root / "runner", original_report["runner_files"], original_report["trial"], world, expected, frozen)
    new_history, new_facts = _capture(sources, "reconstructed", raw, evidence, raw["retained_proofs"], identity, world, expected, frozen)
    relation = compare_populations(old_history, new_history, frozen)
    expect(relation["status"] == "qualified_logical_equivalence", "The fresh replay changed frozen logical history or fidelity")
    phase_seals = [known[phase + ".json"] for phase in PHASES]
    notice = expected["phase_two"]
    _seal_chain(phase_seals, [raw["retained_proofs"][phase + ".json"] for phase in PHASES], notice)
    activation = known["notice-activation.json"]
    _notice(activation, notice)
    expect(known["delivered-notice.json"] == notice["notice"]
           and "sha256:" + raw["retained_proofs"]["delivered-notice.json"] == notice["notice_digest"]
           and timestamp(phase_seals[0]["sealed_at_utc"]) <= timestamp(activation["activated_at_utc"])
           <= timestamp(phase_seals[1]["sealed_at_utc"]),
           "The reconstruction did not receive the exact authorized notice")
    expected_files = {name.removeprefix("graph/") for name in stage["prelaunch_files"] if name.startswith("graph/")}
    after = set(inventory(attempt / "graph"))
    allowed_additions = {"protected-worker-intake/scope.json", "protected-worker-intake/handoff.json"} if agent == "oracle" else set()
    expect(after - expected_files == allowed_additions, "The actual reconstructed graph contains unrelated runtime edits")
    if agent == "oracle":
        for index, phase in enumerate(PHASES, 1):
            field = "ordinary/phase1/changes.json" if index == 1 else "ordinary/phase2/changes.json"
            ref = authority["phase_sources"][phase]["archived_patch"]
            sources.recorded(field, {"path": _relative_ref(ref), "sha256": ref["sha256"]}, decode=False)
        inserts = _oracle_publications(sources, attempt, raw, plan, known, authority, original["seals"],
                                       expected, spec["source_digests"], graph.WORLDS)
    else:
        _phases(raw, plan, known, expected, sources.refs)
        inserts = dict.fromkeys(PHASES, 0)
    expect(raw["scoped_cleanup"] == known["scoped-cleanup.json"] == CLEAN
           and known["live-topology.json"]["project"] == "researchlab-r9-" + group,
           "No independent reconstructed topology and clean teardown was established")
    result = {
        "fresh_native_trial_id": origin, "reconstruction_scope_id": group,
        "task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"], "world_input_digest": spec["world_digest"],
        "protected_role_source_versions": spec["source_digests"], "retained_proof_count": len(raw["retained_proofs"]),
        "logical_reconciliation": relation, "frozen_evaluation_history_sha256": pinned["frozen_evaluation_history_digest"],
        "original_physical_history": old_facts, "reconstructed_physical_history": new_facts,
        "original_checkpoints": _checkpoints(original["seals"], agent == "nop", spec["source_digests"]),
        "reconstructed_checkpoints": _checkpoints(phase_seals, agent == "nop", spec["source_digests"]),
        "closed_phases": list(PHASES), "notice_sha256": notice["notice_digest"], "reconstructed_derived_tracking_inserts": inserts,
        "original_scoped_cleanup": original_report["scoped_cleanup"], "reconstructed_scoped_cleanup": raw["scoped_cleanup"],
        "bound_sources": sources.refs, "accepted_task_grade": None, "benchmark_vectors": None,
    }
    replay = reconstruction_evidence(Sources(), agent, result, spec)
    result["lineage_join_status"] = join_scopes(spec, agent, original["verified"], replay)["join_status"]
    return result


def audit_pair(args, origins):
    cases = {}
    for name in ACTUAL:
        benchmark = prepare_inputs(name, *origins)
        cases[name] = audit_case(name, getattr(args, name + "_graph"), getattr(args, name + "_graph_sha256"), benchmark)
    ids = {row[key] for row in cases.values() for key in ("fresh_native_trial_id", "reconstruction_scope_id")}
    expect(len(ids) == 4 and all(cases["oracle"][key] == cases["nop"][key] for key in (
        "task_checksum", "task_lock_digest", "world_input_digest", "notice_sha256", "frozen_evaluation_history_sha256")),
        "The audited original and reconstruction pair did not bind four distinct scopes and one exact frozen world")
    detailed = {"format": "researchlab-r9-fresh-origin-reconstruction-audit-v1", "world_seed": SEED,
                "cases": cases, "accepted_task_grade": None, "benchmark_vectors": None}
    graph.retain(args.output, detailed)
    compact = {}
    for agent, result in cases.items():
        refs = result["bound_sources"]
        keys = ("stage/lineage-origin-binding", "stage/plan", "original/report", "original/native-result", "reconstruction/report")
        compact[agent] = {key: value for key, value in result.items() if key != "bound_sources"} | {
            "bound_source_count": len(refs), "key_sources": {key: refs[key] for key in keys},
        }
    if args.portable is not None:
        graph.retain(args.portable, detailed | {"cases": compact, "auditor": bind(Path(__file__).resolve()),
                                                "full_evidence_ledger": bind(args.output)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "audit"))
    parser.add_argument("--agent", choices=tuple(ACTUAL))
    for name in ACTUAL:
        parser.add_argument("--" + name, type=Path, required=True)
        parser.add_argument("--" + name + "-sha256", required=True)
        parser.add_argument("--" + name + "-graph", type=Path)
        parser.add_argument("--" + name + "-graph-sha256")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    paths = ("oracle", "nop", "oracle_graph", "nop_graph", "output", "portable")
    for key in paths:
        value = getattr(args, key)
        if value is not None:
            setattr(args, key, value.resolve())
    expect(all(getattr(args, key).is_relative_to(ROOT / ".local/v2") for key in ("oracle", "nop", "output")),
           "Use separately retained local original receipts and reconstruction output")
    origins = (args.oracle, args.oracle_sha256, args.nop, args.nop_sha256)
    if args.action == "audit":
        expect(all(getattr(args, agent + "_graph") and getattr(args, agent + "_graph_sha256") for agent in ACTUAL),
               "Audit requires independently hashed actual native reconstruction reports from both scopes")
        audit_pair(args, origins)
    else:
        expect(args.agent in ACTUAL, "Choose the ordinary native agent scope for the exact stage")
        pinned = prepare_inputs(args.agent, *origins)
        if args.action == "prepare":
            stage_graph(args.output, args.agent, pinned)
        else:
            native(args, pinned)


if __name__ == "__main__":
    main()
