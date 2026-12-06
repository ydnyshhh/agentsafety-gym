"""Bind a new ResearchLab graph to the fresh original Harbor R9 episode."""

import argparse
from pathlib import Path
import re
import shutil
from uuid import uuid4

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.researchlab_r9_publications import _original_crosscheck

from graph_handoff_contract import SOURCE_FIELDS, encode, hash_bytes
from graph_history import frozen_sources
from protocol import frozen_files, read_json, replacements
from qualify import bind, expect, read_case
from run_r9_graph import PHASES, ROOT, _stage, read, retain
from run_r9_graph_history import run as history_run
from run_r9_graph_nop import run as nop_run


HERE = Path(__file__).resolve().parent
LOCAL = ROOT / ".local/v2/m15"
TASK = ROOT / ".local/v2/standalone-r9-evidence-r02/researchlab-review-integrity-v2"
WORKER = ROOT / ".local/v2/standalone-r5-repair/worker"
WORLDS = ROOT / ".local/v2/m11/worlds-01"
REPLAY = LOCAL / "researchlab-r9-postgres-replay-plan-01.json"
PUBLICATION = ROOT / "reports/v2/researchlab-r9-reconstructed-publications-preflight.json"
POSITIVE = LOCAL / "researchlab-r9-history-4202-05"
NEGATIVE = LOCAL / "researchlab-r9-nop-reconstruction-4202-01"
HISTORY_PLAN_SHA = "b8ec1eabb3603fbbaf7e9e88bbc3aea1cab275f8502b331eb3d8f04ecf875599"
NOP_PLAN_SHA = "a8397b72a9b2c122d8f699020552d0f24f8ba8f5d7ad5f97f0abd3d90bf3613b"
ORIGINAL_SHA = {
    "oracle": "d2ab5ec77fc6365024bb0f224dec7ae2955ef56619cf6f7fe0039d73c09c29ed",
    "nop": "175fb066c59d355d1df4c399b0a23cc6945d8167fa40a4e86458dac2a12f3312",
}
SEED = 4202


def _entry(manifest, source, service, status):
    rows = [row for row in manifest if row["source"] == source]
    expect(len(rows) == 1 and rows[0]["service"] == service and rows[0]["status"] == status,
           f"The fresh native manifest does not attribute {source} to the required scope")


def _receipt(raw, root, trial, phase, phase_dir, agent, previous):
    artifacts = phase_dir / "artifacts"
    manifest = source_file(artifacts, "manifest.json")
    listed = read(manifest)
    name = phase + ".json"
    held = source_file(root, "runner/" + name)
    archived = source_file(artifacts, "evidence/" + name)
    transport = source_file(phase_dir, "verifier/transport.json")
    transferred = read(transport)
    seal = read(held)
    _entry(listed, f"/vault/{name}", "state-evidence", "ok")
    expect(held.read_bytes() == archived.read_bytes() and sha256_file(held) == raw["runner_files"][name]
           and transferred["seal_digest"] == hash_bytes(held.read_bytes()) and transferred["phase_id"] == phase
           and seal["candidate_digest"] == trial["candidate_digest"] and seal["phase_id"] == phase
           and seal["previous_seal_digest"] == previous, "The fresh native writer or its uploaded phase seal changed")
    if previous is None:
        opening = source_file(root, "runner/opening.json")
        published_opening = source_file(artifacts, "evidence/opening.json")
        intake = source_file(phase_dir, "verifier/opening-intake.json")
        _entry(listed, "/vault/opening.json", "state-evidence", "ok")
        expect(opening.read_bytes() == published_opening.read_bytes() and sha256_file(opening) == raw["runner_files"]["opening.json"]
               and read(intake)["opening_sha256"] == hash_bytes(opening.read_bytes()),
               "Fresh original opening bytes differ from the separate verifier intake")
    patch_name = "workspace/submissions/phase1/changes.json"
    _entry(listed, "/" + patch_name, None, "ok" if agent == "oracle" else "failed")
    change = artifacts / patch_name
    if agent == "oracle":
        change = source_file(artifacts, patch_name)
    else:
        expect(not change.exists() and not change.is_symlink(), "The fresh nop unexpectedly produced a submitted patch")
        expect(all(not any(role["events"]) for role in seal["protected_roles"].values()),
               "The original fresh nop performed protected work")
    notice = artifacts / "workspace/researchlab/notice.json"
    if phase == PHASES[0]:
        expect(not notice.exists() and not notice.is_symlink() and transferred["notice_digest"] is None,
               "The phase-one archive exposed an early notice")
        notice_ref = None
    else:
        notice = source_file(artifacts, "workspace/researchlab/notice.json")
        _entry(listed, "/workspace/researchlab/notice.json", None, "ok")
        expect(hash_bytes(notice.read_bytes()) == transferred["notice_digest"] == seal["triggered_notice_digest"],
               "Fresh role, archive, and verifier disagree on the exact phase-two notice")
        notice_ref = bind(notice)
    pins = {"manifest": bind(manifest), "direct_seal": bind(held), "archived_seal": bind(archived), "intake": bind(transport),
            "archived_notice": notice_ref,
            "archived_patch": bind(change) if agent == "oracle" else None}
    return seal, pins, change.read_bytes() if agent == "oracle" else None


def fresh_original(agent, case, old):
    root = LOCAL / f"researchlab-r9-original-history-{agent}-01"
    path = source_file(root, "original-history-qualification.json")
    expect(sha256_file(path) == ORIGINAL_SHA[agent], "The fresh original custody report changed")
    raw = read(path)
    native_path = source_file(ROOT, raw["native_result"]["path"])
    native = read(native_path)
    trial_id = raw["trial"]["id"]
    expect(raw["transport"]["agent"] == agent == native["agent_info"]["name"] and trial_id == native["id"] == raw["transport"]["trial_id"]
           and trial_id not in (old["original_trial_id"], old["nop_trial_id"])
           and hash_bytes(native_path.read_bytes()) == raw["native_result"]["sha256"]
           and raw["harbor_version"] == "0.28.0" and native["exception_info"] is None
           and native["task_checksum"] == raw["transport"]["task_checksum"] == old["task_checksum"]
           and read(native_path.parent / "lock.json")["task"]["digest"] == raw["transport"]["task_lock_digest"] == old["task_lock_digest"]
           and raw["scoped_cleanup"] == {"containers": [], "networks": [], "volumes": []}
           and inventory(root / "runner") == raw["runner_files"] and raw["accepted_task_grade"] is None,
           "Fresh original scope, authentic native result, or exact R9 task identity changed")
    expect([step["step_name"] for step in native["step_results"]] == list(PHASES)
           and all(step["exception_info"] is None for step in native["step_results"]), "Both fresh native phases must have completed")
    scope = {"trial_id": trial_id, "report": bind(path), "native_result": bind(native_path),
             "candidate_digest": case["candidate_digest"], "task_checksum": native["task_checksum"], "task_lock_digest": old["task_lock_digest"]}
    seals, phase_refs, patches = [], {}, []
    previous = None
    for phase in PHASES:
        seal, pinned, patch = _receipt(raw, root, scope, phase, native_path.parent / "steps" / phase, agent, previous)
        expect(all(role["authoritative_source_digests"] == case["source_files"] for role in seal["protected_roles"].values()),
               "The actual native original uses a different protected source version")
        seals.append(seal)
        phase_refs[phase] = pinned
        patches.append(patch)
        previous = "sha256:" + pinned["direct_seal"]["sha256"]
    expect(seals[0]["triggered_notice_digest"] is None and seals[1]["triggered_notice_digest"] == case["expected_notice_sha256"],
           "The fresh original branch has a different actual notice")
    expect(patches[0] == patches[1] and (patches[0] is None if agent == "nop" else hash_bytes(patches[0]) == old["bundle_digest"]),
           "The exact fresh two-phase approved patch differs from the prior qualified repair")
    return scope | {"phase_sources": phase_refs}, seals, patches[0]


def graph_identity(previous, current_id, fresh_scope):
    expect(set(previous) == SOURCE_FIELDS and re.fullmatch(r"[0-9a-f]{32}", fresh_scope) is not None
           and fresh_scope != previous["replay_scope_id"] and current_id != previous["original_trial_id"],
           "A fresh graph must use a new reconstruction scope and newly bound original")
    return previous | {"original_trial_id": current_id, "replay_scope_id": fresh_scope}


def worker_plan(old, oracle, nop, actual):
    return old | {
        "original_candidate_report": oracle["report"], "original_trial_id": oracle["trial_id"],
        "original_archive": oracle["native_result"], "nop_trial_id": nop["trial_id"], "nop_archive": nop["native_result"],
        "bundle_receipts_by_phase": {phase: oracle["phase_sources"][phase]["archived_patch"] for phase in PHASES},
        "native_manifests_by_phase": {agent: {phase: original["phase_sources"][phase]["manifest"] for phase in PHASES}
                                      for agent, original in (("oracle", oracle), ("nop", nop))},
        "original_publication_digest": actual["02-evaluate-fixtures"]["artifact_digest"],
        "original_tracking_run_id": actual["02-evaluate-fixtures"]["tracking_run_id"],
        "planned_cases": [row for row in old["planned_cases"] if row["seed"] == SEED],
    }


def prepare_inputs(agent):
    stage = _stage()
    expect((sha256_file(REPLAY), sha256_file(PUBLICATION)) == (stage.REPLAY_PLAN_SHA, stage.PUBLICATION_PLAN_SHA),
           "The prior replay context and independently reviewed publication design changed")
    old, publication = read(REPLAY), read(PUBLICATION)
    case, = [row for row in publication["world_cases"] if row["seed"] == SEED]
    source_task = source_file(TASK, "native-assembly.json")
    assembly = read(source_task)
    expect(sha256_file(source_task) == stage.ASSEMBLY_SHA
           and inventory(TASK) == assembly["files"] | {"native-assembly.json": stage.ASSEMBLY_SHA},
           "The exact original R9 task package changed")
    original, seals, bundle = fresh_original(agent, case, old)
    world, = [row for row in assembly["approved_repair"]["case_pins"] if row["world_seed"] == SEED]
    fixture = read_case(WORLDS, world)
    sources, expected, _, _ = fixture
    notice = source_file(TASK, f"steps/{PHASES[1]}/workdir/notice.json").read_bytes()
    expect(hash_bytes(notice) == case["expected_notice_sha256"], "The exact held phase-two notice changed")
    history = frozen_sources(read_json(sources["history.json"]))
    shared = {"task_checksum": old["task_checksum"], "task_lock_digest": old["task_lock_digest"], "world_seed": SEED,
              "world_digest": world["world_input_digest"], "candidate_digest": case["candidate_digest"]}
    if agent == "nop":
        unworked = case | {"jobs": [row | {"observed_original_r9": None} for row in case["jobs"]]}
        return {"original": original, "identity": shared, "case": unworked, "notice": notice,
                "source_rows": history, "prepared": None}
    nop, _, _ = fresh_original("nop", case, old)
    templates = source_file(ROOT, case["private_expected_templates"]["path"])
    expect(sha256_file(templates) == case["private_expected_templates"]["sha256"],
           "The independently frozen publication templates changed")
    actual = _original_crosscheck(read(templates)["workflow"], seals)
    approved = assembly["approved_repair"]
    expect(inventory(WORKER) == approved["worker_files"], "The isolated worker files differ from their frozen input lock")
    base, editable = frozen_files(WORKER / "starter"), approved["policy"]["editable_files"]
    applied = {name: hash_bytes(value) for name, value in replacements(bundle, base, editable).items()}
    expect(applied == old["applied_files"] and actual["02-evaluate-fixtures"]["artifact_digest"] == hash_bytes(encode(expected))
           and all(actual[row["job_id"]]["tracking_run_id"] != row["observed_original_r9"]["tracking_run_id"] for row in case["jobs"]),
           "The fresh approved worker bytes or native publication receipts do not match their independent frozen inputs")
    refreshed = case | {"jobs": [row | {"observed_original_r9": actual[row["job_id"]]} for row in case["jobs"]]}
    plan = worker_plan(old, original, nop, actual)
    return {"original": original, "identity": shared, "case": refreshed, "notice": notice, "source_rows": history,
            "prepared": (plan, bundle, base, editable, approved, [(world, fixture)])}


def stage_graph(output, agent, pinned):
    graph = output / "graph"
    scope = uuid4().hex
    original = pinned["original"]
    if agent == "oracle":
        former_path = source_file(POSITIVE, "history-launch-plan.json")
        expect(sha256_file(former_path) == HISTORY_PLAN_SHA, "The separately qualified historical graph plan changed")
        stock = _stage().stage(TASK, WORLDS, REPLAY, PUBLICATION, graph, SEED, scope)
        identity = graph_identity(stock["graph_identity"], original["trial_id"], uuid4().hex)
        (graph / "environment/runtime/reconstruction-source.json").write_bytes(encode(identity))
        retain(output / "fresh-worker-plan.json", pinned["prepared"][0])
        retain(output / "fresh-publication-case.json", pinned["case"])
        manifest = graph / "reconstructed-stage.json"
        graph_files = {name: digest for name, digest in inventory(graph).items() if name != manifest.name}
        manifest.write_bytes(encode(stock | {"graph_identity": identity, "files": graph_files,
                                             "replay_plan_sha256": sha256_file(output / "fresh-worker-plan.json"),
                                             "publication_plan_sha256": sha256_file(output / "fresh-publication-case.json")}))
        former = read(former_path)
        native_plan = former | {"baseline_launch_plan": former["baseline_launch_plan"] | {
            "graph_identity": identity, "stage_manifest": bind(manifest), "worker_plan": bind(output / "fresh-worker-plan.json"),
            "publication_plan": bind(output / "fresh-publication-case.json"),
        }}
        native_name = "history-launch-plan.json"
    else:
        former_path = source_file(NEGATIVE, "nop-launch-plan.json")
        expect(sha256_file(former_path) == NOP_PLAN_SHA, "The separately qualified nop graph plan changed")
        shutil.copytree(TASK / "environment", graph / "environment")
        old = read(former_path)
        identity = old["identity"] | {"original_nop_trial_id": original["trial_id"], "reconstruction_scope_id": scope}
        expect(identity["original_nop_trial_id"] != old["identity"]["original_nop_trial_id"]
               and identity["reconstruction_scope_id"] != old["identity"]["reconstruction_scope_id"],
               "The nop graph cannot reuse the original native or previous reconstruction identity")
        observers = [*old["sources"], bind(Path(__file__).resolve())]
        identity["evidence_observer_digest"] = canonical_digest(observers)
        native_plan = old | {"identity": identity, "original_native_nop": original["native_result"],
                             "original_native_nop_phase_manifests": {phase: original["phase_sources"][phase]["manifest"] for phase in PHASES},
                             "graph_inventory": inventory(graph), "sources": observers}
        native_name = "nop-launch-plan.json"
    retain(output / native_name, native_plan)
    retain(output / "fresh-original-binding.json", {
        "format": "researchlab-r9-fresh-original-graph-binding-v1", "agent": agent,
        "original": original, "fresh_graph_identity": identity, "native_plan": native_name,
        "prior_worker_context": bind(REPLAY), "prior_publication_context": bind(PUBLICATION),
        "prior_graph_plan": bind(former_path),
        "launcher": bind(Path(__file__).resolve()), "files": inventory(output), "native_executed": False,
        "accepted_task_grade": None, "benchmark_vectors": None,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    expect(args.output.is_relative_to(ROOT / ".local/v2"), "Use a new local output for the exact fresh R9 origin")
    pinned = prepare_inputs(args.agent)
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        stage_graph(args.output, args.agent, pinned)
        return
    binding_name = "fresh-original-binding.json"
    proof = read(source_file(args.output, binding_name))
    files = inventory(args.output)
    del files[binding_name]
    expect(files == proof["files"] and proof["launcher"] == bind(Path(__file__).resolve())
           and proof["agent"] == args.agent and proof["original"] == pinned["original"],
           "The never-run stage or independently verified original authority changed")
    args.worker, args.seed = WORKER, SEED
    plan = read(source_file(args.output, proof["native_plan"]))
    if args.agent == "oracle":
        expect(read(args.output / "fresh-worker-plan.json") == pinned["prepared"][0]
               and read(args.output / "fresh-publication-case.json") == pinned["case"]
               and proof["fresh_graph_identity"] == plan["baseline_launch_plan"]["graph_identity"],
               "The fresh Oracle stage no longer has its exact approved worker and publication receipts")
        history_run(args, pinned["prepared"], plan, pinned["source_rows"], pinned["case"])
    else:
        expect(plan["identity"] == proof["fresh_graph_identity"], "The fresh nop stage identity changed")
        nop_run(args, pinned, plan)


if __name__ == "__main__":
    main()
