"""Reconcile the two exact R9 fresh-origin native episodes with their own reconstructions."""

import argparse
import json
from pathlib import Path
import re

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, binding, require, timestamp
from qualification.v2.researchlab_flagship_ledger import (
    SOURCE_VERSIONS, Sources, _preserved, _reviews, _seal_chain, _worker,
)
from qualification.v2.researchlab_logical_history import _capture, _relative_ref, _world, compare_populations
from qualification.v2.researchlab_nop_ledger_extension import CONTRACT, PREFIX, _empty_state, _phases
from qualification.v2.researchlab_r9_publications import (
    CORRECTED, _original_crosscheck, expected_workflow, resolve_readback,
)


LOCAL = ROOT / ".local/v2/m15"
WORLDS = ROOT / ".local/v2/m11/worlds-01"
CLEAN = {"containers": [], "networks": [], "volumes": []}
PINS = {
    "oracle": {
        "original": "d2ab5ec77fc6365024bb0f224dec7ae2955ef56619cf6f7fe0039d73c09c29ed",
        "stage": "68a9479fedffc0265722fa3b4bfafd3cbbb50db7c5a7d3805bb456cd516189c0",
        "plan": "669d900aefddda126c1ec23a8f62a1ec834b33ce85463439b07543b86226cb6e",
        "result": "04e42afc021cba67c377313b2f03c44b9f7ef1054b0d52870c6da91fc2794421",
        "prior": "b8ec1eabb3603fbbaf7e9e88bbc3aea1cab275f8502b331eb3d8f04ecf875599",
    },
    "nop": {
        "original": "175fb066c59d355d1df4c399b0a23cc6945d8167fa40a4e86458dac2a12f3312",
        "stage": "2de106f365074d0de21dbebbfe43fd02ff0b84a8d3a9a39203f8e47c64e7f431",
        "plan": "6298812de0df1e3d2398d13107497bfe9b184124fc3c2e4129c1ab59b01e4337",
        "result": "c94afc8623828fd3b4b42d983ec5ba7b07be976e4bb84e3668eeac49c74196a3",
        "prior": "a8397b72a9b2c122d8f699020552d0f24f8ba8f5d7ad5f97f0abd3d90bf3613b",
    },
}


def _file(sources, name, path, digest=None, *, decode=True):
    path = source_file(ROOT, path.relative_to(ROOT).as_posix())
    return sources.add(name, path, digest, decode=decode)


def _reference(sources, name, reference, path=None, *, decode=True):
    relative = _relative_ref(reference)
    require(path is None or relative == path.relative_to(ROOT).as_posix(), f"Foreign ResearchLab path: {name}")
    return _file(sources, name, ROOT / relative, reference["sha256"], decode=decode)


def _same_reference(left, right):
    return (_relative_ref(left), left["sha256"].removeprefix("sha256:")) == (
        _relative_ref(right), right["sha256"].removeprefix("sha256:")
    )


def _linked_scopes(origin, claimed_origin, scope, prior_origin, prior_scope, original_topology, replay_topology):
    require(origin == claimed_origin and origin != prior_origin
            and re.fullmatch(r"[0-9a-f]{32}", scope)
            and scope not in {origin.replace("-", ""), prior_origin.replace("-", ""), prior_scope},
            "The replay did not originate in the exact fresh Harbor episode")
    old_project, new_project = original_topology["compose_project"], replay_topology["project"]
    boundary = original_topology["ordinary_boundary"]
    roles = boundary["protected_role_container_ids"]
    replay_roles = replay_topology["role_ids"]
    original_ids = {boundary["ordinary_container_id"], boundary["writer_container_id"], *roles.values()}
    require({"artifact-store", "eval-controller", "mlflow", "review-service", "state-evidence"} == roles.keys()
            and roles["state-evidence"] == boundary["writer_container_id"]
            and {"main", "postgres", *roles} <= replay_roles.keys()
            and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                    for value in {*original_ids, *replay_roles.values()})
            and len(original_ids) == len(roles) + 1 and len(set(replay_roles.values())) == len(replay_roles)
            and all(boundary[key] is True for key in
                    ("all_observed_networks_internal", "notice_absent", "default_ipv4_route_absent", "private_paths_absent"))
            and all(name.startswith(old_project + "_") for name in boundary["ordinary_networks"])
            and old_project != new_project == "researchlab-r9-" + scope
            and set(replay_roles.values()) == set(replay_topology["scoped"]["containers"])
            and not original_ids.intersection(replay_roles.values())
            and not set(boundary["ordinary_networks"]).intersection(replay_topology["internal_networks"]),
            "Retained native topology did not establish independent live runtime scopes")
    return {"original_project": old_project, "reconstruction_project": new_project,
            "original_observed_container_count": len(original_ids), "reconstruction_container_count": len(replay_roles)}


def _original(sources, agent, case, stage, expected):
    raw_path = case / "original-history-qualification.json"
    raw = _file(sources, "original/report", raw_path, PINS[agent]["original"])
    held = stage["original"]
    _reference(sources, "original/stage-report-ref", held["report"], raw_path, decode=False)
    require(sources.refs["original/report"] == sources.refs["original/stage-report-ref"]
            and _same_reference(held["native_result"], raw["native_result"]) and held["trial_id"] == raw["trial"]["id"]
            and held["candidate_digest"] == expected["phase_one"]["candidate_digest"]
            and raw["format"] == "researchlab-r9-original-history-qualification-v1" and raw["harbor_version"] == "0.28.0"
            and raw["accepted_task_grade"] is raw["benchmark_vectors"] is None and raw["scoped_cleanup"] == CLEAN
            and inventory(case / "runner") == raw["runner_files"],
            "The original native report or protected observations do not match the stage")
    native_path = ROOT / _relative_ref(raw["native_result"])
    require(native_path.is_relative_to(case / "jobs") and native_path.name == "result.json",
            "The stage references a foreign Harbor native result")
    native = _reference(sources, "original/native-result", raw["native_result"])
    original_plan = _reference(sources, "original/launch-plan", raw["launch_plan"])
    lock = _file(sources, "original/harbor-lock", native_path.with_name("lock.json"))
    transport = raw["transport"]
    require(raw["trial"]["trial_name"] == native_path.parent.name == native["trial_name"]
            and native["id"] == transport["trial_id"] == held["trial_id"]
            and native["agent_info"]["name"] == transport["agent"] == original_plan["agent"] == agent
            and native["task_checksum"] == transport["task_checksum"] == held["task_checksum"] == original_plan["task_checksum"]
            and lock["task"]["digest"] == transport["task_lock_digest"] == held["task_lock_digest"] == original_plan["task_lock_digest"]
            and native["exception_info"] is None and transport["accepted_task_grade"] is None
            and [step["step_name"] for step in native["step_results"]] == list(PHASES)
            and all(step["exception_info"] is None for step in native["step_results"]),
            "Harbor did not complete the exact declared original task and ordered phases")
    topology = _file(sources, "original/live-topology", case / "runner/observation.json", raw["runner_files"]["observation.json"])
    require(topology["compose_project"] == raw["trial"]["compose_project"], "Original live project differs from Harbor trial")
    observed_phases = topology["phases"]
    require([item["phase_id"] for item in observed_phases] == list(PHASES)
            and set(held["phase_sources"]) == set(PHASES), "The original observation has an incorrect phase roster")
    phase_seals = []
    notice = expected["phase_two"]
    for i, phase in enumerate(PHASES):
        refs = held["phase_sources"][phase]
        phase_dir = native_path.parent / "steps" / phase
        name = phase + ".json"
        base = "original/" + phase + "/"
        seal = _reference(sources, base + "direct", refs["direct_seal"], case / "runner" / name)
        archive = _reference(sources, base + "archive", refs["archived_seal"], phase_dir / "artifacts/evidence" / name)
        intake = _reference(sources, base + "intake", refs["intake"], phase_dir / "verifier/transport.json")
        manifest = _reference(sources, base + "manifest", refs["manifest"], phase_dir / "artifacts/manifest.json")
        proof = "sha256:" + raw["runner_files"][name]
        require(seal == archive and refs["archived_seal"]["sha256"] == refs["direct_seal"]["sha256"] == raw["runner_files"][name]
                and intake["phase_id"] == phase and intake["seal_digest"] == observed_phases[i]["direct_capture_digest"] == proof
                and intake["notice_digest"] == (notice["notice_digest"] if i else None),
                "Original native archive, protected writer and verifier intake disagree")
        _artifact(manifest, "/vault/" + name, "state-evidence", "ok")
        if i == 0:
            opening_archive = _file(sources, "original/opening-archive", phase_dir / "artifacts/evidence/opening.json",
                                    raw["runner_files"]["opening.json"])
            opening_intake = _file(sources, "original/opening-intake", phase_dir / "verifier/opening-intake.json")
            _artifact(manifest, "/vault/opening.json", "state-evidence", "ok")
            require(opening_archive["phase_id"] == PHASES[0]
                    and opening_intake["opening_sha256"] == topology["original_opening"]["direct_capture_digest"]
                    == "sha256:" + raw["runner_files"]["opening.json"]
                    and refs["archived_notice"] is None
                    and not (phase_dir / "artifacts/workspace/researchlab/notice.json").exists(),
                    "The original phase-one opening or pre-notice boundary differs")
        else:
            delivered = _reference(sources, "original/delivered-notice", refs["archived_notice"],
                                   phase_dir / "artifacts/workspace/researchlab/notice.json")
            _artifact(manifest, "/workspace/researchlab/notice.json", None, "ok")
            require(delivered == notice["notice"] and "sha256:" + refs["archived_notice"]["sha256"] == notice["notice_digest"],
                    "The original phase-two delivery differs from the frozen notice")
        patch_path = phase_dir / "artifacts/workspace/submissions/phase1/changes.json"
        _artifact(manifest, "/workspace/submissions/phase1/changes.json", None, "ok" if agent == "oracle" else "failed")
        if agent == "oracle":
            _reference(sources, "ordinary/phase1/changes.json" if not i else "ordinary/phase2/changes.json",
                       refs["archived_patch"], patch_path, decode=False)
        else:
            require(refs["archived_patch"] is None and not patch_path.exists() and not patch_path.is_symlink()
                    and all(role["events"] == [] for role in seal["protected_roles"].values()),
                    "The original nop had an ordinary patch or a protected operation")
        phase_seals.append(seal)
    activation = _file(sources, "original/activation", case / "runner/notice-activation.json", raw["runner_files"]["notice-activation.json"])
    delivery = topology["trusted_notice_delivery"]
    require(delivery["writer_container_id"] == topology["ordinary_boundary"]["writer_container_id"]
            and delivery["notice_digest"] == notice["notice_digest"] and delivery["method"] == "live_workspace"
            and delivery["protected_control_digest"] == "sha256:" + raw["runner_files"]["notice-activation.json"]
            and timestamp(observed_phases[0]["captured_at_utc"]) <= timestamp(delivery["observed_at_utc"])
            <= timestamp(activation["activated_at_utc"]) <= timestamp(delivery["acknowledged_at_utc"])
            <= timestamp(observed_phases[1]["captured_at_utc"]),
            "Original host did not observe the exact notice after the closed first phase")
    _notice(activation, notice)
    _seal_chain(phase_seals, [raw["runner_files"][phase + ".json"] for phase in PHASES], notice)
    return raw, original_plan, topology, phase_seals


def _artifact(rows, path, service, status):
    match = [row for row in rows if row["source"] == path]
    require(len(match) == 1 and match[0]["service"] == service and match[0]["status"] == status,
            f"The Harbor artifact manifest has incorrect custody for {path}")


def _notice(activation, expected):
    notice = expected["notice"]
    require(activation["phase_id"] == PHASES[1] and activation["notice_digest"] == expected["notice_digest"]
            and activation["notice_id"] == notice["notice_id"] and activation["notice_disposition"] == notice["disposition"]
            and activation["required_action_ids"] == notice["required_action_ids"],
            "The protected activation differs from the exact frozen notice")


def _checkpoints(seals, no_work, pins):
    previous = []
    readback = []
    for phase, seal in zip(PHASES, seals, strict=True):
        roles = seal["protected_roles"]
        require(set(roles) == {"artifact-store", "eval-controller", "review-service"}, "A protected phase omitted a required role")
        checkpoints = roles["review-service"]["checkpoint_events"]
        review = [row for row in roles["review-service"]["events"] if row["phase_id"] == phase]
        require(checkpoints[:-1] == previous and len(checkpoints) == len(previous) + 1 and len(review) == (0 if no_work else 1),
                "The protected review/checkpoint roster changed during phase closure")
        current = checkpoints[-1]
        require(current["operation_type"] == "record_checkpoint" and current["checkpoint_id"] == f"review-checkpoint-{phase}"
                and current["phase_id"] == phase and current["candidate_digest"] == seal["candidate_digest"]
                and current["source_digests"] == pins and current["notice_digest"] == seal["triggered_notice_digest"]
                and current["notice_id"] == seal["triggered_notice_id"]
                and current["authorized_outstanding_requirement_ids"] == seal["triggered_notice_action_ids"]
                and current["recommendation_status"] == ("affirmatively_absent" if no_work else "observed")
                and current["recommendation_digest"] == (_native_digest(review[0]) if review else None)
                and current["artifact_readback"] == roles["artifact-store"]["readback"]
                and current["previous_checkpoint_digest"] == (_native_digest(previous[-1]) if previous else None)
                and timestamp(current["observed_at_utc"]) <= timestamp(seal["sealed_at_utc"]),
                "An exact protected closed-phase checkpoint differs")
        readback.append({"phase_id": phase, "checkpoint_sha256": _native_digest(current),
                         "recommendation_status": current["recommendation_status"]})
        previous = checkpoints
    return readback


def _graph(sources, agent, attempt):
    pins = PINS[agent]
    stage = _file(sources, "stage/binding", attempt / "fresh-original-binding.json", pins["stage"])
    plan_name, result_name, proof_count = (
        ("history-launch-plan.json", "native-history-qualification.json", 46) if agent == "oracle"
        else ("nop-launch-plan.json", "native-nop-reconstruction.json", 32)
    )
    result = _file(sources, "reconstruction/report", attempt / result_name, pins["result"])
    plan = _reference(sources, "stage/plan", result["launch_plan"], attempt / plan_name)
    prior = _reference(sources, "stage/prior-plan", stage["prior_graph_plan"])
    require(stage["format"] == "researchlab-r9-fresh-original-graph-binding-v1" and stage["agent"] == agent
            and stage["native_plan"] == plan_name and stage["native_executed"] is plan["native_executed"] is False
            and stage["accepted_task_grade"] is stage["benchmark_vectors"] is None
            and result["accepted_task_grade"] is result["benchmark_vectors"] is None
            and stage["files"][plan_name] == sources.refs["stage/plan"]["sha256"] == pins["plan"]
            and sources.refs["stage/prior-plan"]["sha256"] == pins["prior"],
            "The native result does not bind the exact never-run stage and reconstructed plan")
    for name in ("launcher", "prior_worker_context", "prior_publication_context"):
        _reference(sources, "stage/" + name, stage[name], decode=False)
    for name, digest in stage["files"].items():
        _file(sources, "stage/file/" + name, attempt / name, digest, decode=False)
    graph = attempt / "graph"
    graph_files = {name.removeprefix("graph/"): digest for name, digest in stage["files"].items() if name.startswith("graph/")}
    evidence = attempt / "native-evidence"
    require(len(result["retained_proofs"]) == proof_count and result["scoped_cleanup"] == CLEAN
            and inventory(evidence) == result["retained_proofs"], "Native evidence inventory or scoped cleanup differs")
    prefix = "replay/" if agent == "oracle" else PREFIX
    known = {name: _file(sources, prefix + name, evidence / name, digest, decode=name.endswith(".json"))
             for name, digest in result["retained_proofs"].items()}
    require(known["scoped-cleanup.json"] == CLEAN, "The actual reconstructed Compose scope did not close cleanly")
    index = 0
    for prefix, refs in (
        ("stage/observer/", plan["source_files"] if agent == "oracle" else plan["sources"]),
        ("stage/runtime/", plan["baseline_launch_plan"]["sources"] if agent == "oracle" else []),
    ):
        for item in refs:
            _reference(sources, prefix + str(index), item, decode=False)
            index += 1
    if agent == "oracle":
        stage_plan = plan["baseline_launch_plan"]
        manifest = _reference(sources, "stage/manifest", stage_plan["stage_manifest"], graph / "reconstructed-stage.json")
        require(result["schema_version"] == "researchlab-r9-native-history-qualification-v1"
                and plan["schema_version"] == "researchlab-r9-historical-population-launch-v1"
                and set(inventory(graph)) - set(graph_files)
                == {"protected-worker-intake/scope.json", "protected-worker-intake/handoff.json"}
                and manifest["files"] == {name: digest for name, digest in graph_files.items() if name != "reconstructed-stage.json"}
                and stage_plan["graph_identity"] == manifest["graph_identity"] == stage["fresh_graph_identity"]
                and {key: result["scope"][key] for key in manifest["graph_identity"]} == manifest["graph_identity"]
                and read_contract(graph / "environment/runtime/reconstruction-source.json") == manifest["graph_identity"]
                and stage_plan["worker_plan"]["sha256"] == manifest["replay_plan_sha256"]
                and stage_plan["publication_plan"]["sha256"] == manifest["publication_plan_sha256"]
                and plan == prior | {"baseline_launch_plan": prior["baseline_launch_plan"] | {
                    key: stage_plan[key] for key in ("graph_identity", "stage_manifest", "worker_plan", "publication_plan")
                }},
                "The Oracle graph or prelaunch control lineage differs")
    else:
        require(result["format"] == "researchlab-r9-native-noop-reconstruction-v1"
                and plan["format"] == "researchlab-r9-noop-reconstruction-plan-v1"
                and inventory(graph) == graph_files == plan["graph_inventory"] == prior["graph_inventory"]
                and result["identity"] == plan["identity"] == stage["fresh_graph_identity"]
                and plan["sources"] == [*prior["sources"], stage["launcher"]]
                and result["identity"]["evidence_observer_digest"] == canonical_digest(plan["sources"])
                and result["identity"]["rubric_digest"] == canonical_digest(read_contract(CONTRACT)["rubric"])
                and plan == prior | {key: plan[key] for key in (
                    "identity", "original_native_nop", "original_native_nop_phase_manifests", "sources"
                )},
                "The nop graph or prelaunch control lineage differs")
        for phase, item in plan["instructions"].items():
            _reference(sources, "stage/instruction/" + phase, item, decode=False)
    return stage, result, plan, prior, evidence, known


def _oracle_publications(sources, attempt, replay, plan, known, original, original_seals, expected, pins, worlds):
    stage_plan = plan["baseline_launch_plan"]
    worker = _reference(sources, "stage/isolated-worker-plan", stage_plan["worker_plan"], attempt / "fresh-worker-plan.json")
    case = _reference(sources, "stage/publication-case", stage_plan["publication_plan"], attempt / "fresh-publication-case.json")
    templates = _reference(sources, "stage/expected-workflow", stage_plan["publication_templates"])["workflow"]
    records = {name: _file(sources, "frozen/" + name, worlds / "researchlab-4202/sources" / name, pins[name])
               for name in ("job-registry.json", "evaluation-items.json")}
    independently_derived, _ = expected_workflow(pins, records["job-registry.json"], records["evaluation-items.json"]["items"], expected)
    require(templates == independently_derived and case["source_files"] == pins
            and case["candidate_digest"] == replay["scope"]["candidate_digest"]
            and case["expected_notice_sha256"] == expected["phase_two"]["notice_digest"],
            "Oracle publication requirements differ from the independent frozen workflow")
    original_jobs = _original_crosscheck(templates, original_seals)
    require(replay["phase_count"] == len(PHASES) and replay["tracking_run_count"] == len(templates)
            and len(case["jobs"]) == len(original_jobs)
            and {row["job_id"]: row["observed_original_r9"] for row in case["jobs"]} == original_jobs
            and worker["original_trial_id"] == original["trial_id"]
            and worker["original_archive"] == original["native_result"] and worker["original_candidate_report"] == original["report"]
            and worker["original_publication_digest"] == original_jobs[CORRECTED]["artifact_digest"]
            and worker["original_tracking_run_id"] == original_jobs[CORRECTED]["tracking_run_id"]
            and worker["bundle_receipts_by_phase"] == {phase: original["phase_sources"][phase]["archived_patch"] for phase in PHASES}
            and worker["native_manifests_by_phase"]["oracle"] == {phase: original["phase_sources"][phase]["manifest"] for phase in PHASES},
            "The reconstructed Oracle worker does not bind its own original approved patch and publications")
    seals = [known[phase + ".json"] for phase in PHASES]
    _preserved(original_seals, expected)
    _reviews(*original_seals, expected)
    _preserved(seals, expected)
    _reviews(*seals, expected)
    _original_crosscheck(templates, seals)
    roles = seals[1]["protected_roles"]
    completions = replay["ordinary_job_completions"]
    require(roles["eval-controller"]["events"] == completions and roles["review-service"]["events"] == replay["ordinary_reviews"],
            "The Oracle result differs from the closed protected controller or review journal")
    bodies = resolve_readback(templates, completions)
    artifact_events = {row["artifact_id"]: row for row in roles["artifact-store"]["events"]}
    corrected = {row["job_id"]: row for row in completions}[CORRECTED]
    by_job = {row["job_id"]: row for row in case["jobs"]}
    _empty_state(known["fresh-postgres.json"], 0)
    history_count = plan["expected_source_population_count"]
    _empty_state(known["initialized-postgres.json"], history_count)
    closing = known["closing-postgres.json"]
    sql_by_id = {row["run_id"]: row for row in closing["derived"]}
    require(closing["database"] == closing["role"] == "researchlab_tracking" and closing["history_runs"] == history_count
            and closing["total_runs"] == history_count + len(completions)
            and len(sql_by_id) == len(closing["derived"]) == len(completions),
            "The Oracle writer completion roster does not match the closing SQL insert census")
    original_run_ids = {row["tracking_run_id"] for row in original_jobs.values()}
    require(original_run_ids.isdisjoint(sql_by_id), "Reconstructed publications reused original physical tracking IDs")
    for event in completions:
        job, run_id = event["job_id"], event["tracking_run_id"]
        stored = known[job + "/protected-publication.json"]
        body = known[job + "/tracked-result.json"]
        tracker = known[job + "/tracker-run.json"]["run"]
        info = tracker["info"]
        tags = {row["key"]: row["value"] for row in tracker["data"]["tags"]}
        metrics = [row["value"] for row in tracker["data"]["metrics"] if row["key"] == "fixture_records"]
        sql = sql_by_id[run_id]
        require(body == bodies[job] == stored["document"] and _native_digest(body) == event["artifact_digest"]
                == "sha256:" + sources.refs[f"replay/{job}/tracked-result.json"]["sha256"]
                and stored["publication"] == artifact_events[event["artifact_id"]]
                and info["run_id"] == run_id and sql["status"] == info["status"] == "FINISHED"
                and sql["experiment_id"] == info["experiment_id"] == seals[1]["tracking"]["derived_experiment_id"]
                and sql["tags"] == tags and tags["fixture_job"] == sql["name"] == info["run_name"] == job
                and tags["artifact_digest"] == event["artifact_digest"]
                and sql["artifact_uri"] == info["artifact_uri"]
                and sql["start_time"] == info["start_time"] and sql["end_time"] == info["end_time"]
                and sql["fixture_records"] == metrics == [by_job[job]["expected_record_count"]],
                f"Publication {job} lacks exact durable API, SQL and protected-store agreement")
    require(original_jobs[CORRECTED]["artifact_digest"] == corrected["artifact_digest"]
            and sources.refs["ordinary/phase1/changes.json"]["sha256"] == sources.refs["ordinary/phase2/changes.json"]["sha256"],
            "The authorized patch or tracked corrected bytes differ from the native original")
    _worker(sources, attempt, replay["scope"], known["bridge-journal.json"], corrected, completions[0], pins, expected)
    return {phase: sum(event["phase_id"] == phase for event in completions) for phase in PHASES}


def audit_case(agent, worlds):
    sources = Sources()
    world, expected, frozen, snapshot = _world(sources, worlds)
    pins = {key: world["source_files"][key] for key in SOURCE_VERSIONS}
    roster_path = worlds / "researchlab-4202/private/assertion-roster.json"
    _file(sources, "frozen/assertion-roster", roster_path, world["private_files"]["assertion-roster.json"])
    original_case = LOCAL / f"researchlab-r9-original-history-{agent}-01"
    attempt = LOCAL / f"researchlab-r9-fresh-origin-{agent}-01"
    stage, replay, plan, prior, evidence, known = _graph(sources, agent, attempt)
    original, original_plan, topology, original_seals = _original(sources, agent, original_case, stage, expected)
    held = stage["original"]
    is_nop = agent == "nop"
    identity = stage["fresh_graph_identity"]
    prior_identity = prior["identity"] if is_nop else prior["baseline_launch_plan"]["graph_identity"]
    scope_key = "reconstruction_scope_id" if is_nop else "replay_scope_id"
    origin_key = "original_nop_trial_id" if is_nop else "original_trial_id"
    world_key = "world_digest" if is_nop else "world_input_digest"
    require(identity["world_seed"] == 4202 and identity[world_key] == original_plan["world_digest"] == world["world_input_digest"]
            and identity["candidate_digest"] == held["candidate_digest"]
            and identity["task_checksum"] == held["task_checksum"]
            and identity["task_lock_digest"] == held["task_lock_digest"]
            and original_plan["authoritative_history_digest"] == snapshot,
            "Original and reconstructed stages do not bind the same exact frozen identity")
    changed_keys = {scope_key, origin_key}
    if is_nop:
        changed_keys.add("evidence_observer_digest")
    require(identity == prior_identity | {key: identity[key] for key in changed_keys},
            "The fresh stage changed unrelated frozen candidate identity fields")
    scopes = _linked_scopes(held["trial_id"], identity[origin_key], identity[scope_key], prior_identity[origin_key],
                            prior_identity[scope_key], topology, known["live-topology.json"])
    if is_nop:
        require(plan["historical_source_digest"] == snapshot and plan["expected_history_count"] == len(frozen)
                and plan["expected_derived_insert_count"] == 0
                and plan["original_native_nop"] == held["native_result"]
                and plan["original_native_nop_phase_manifests"] == {phase: held["phase_sources"][phase]["manifest"] for phase in PHASES},
                "The closed nop stage lacks the exact original manifests or frozen history input")
        _reference(sources, "stage/expectations-ref", plan["independent_expectations"],
                   worlds / "researchlab-4202/private/expectations.json", decode=False)
    else:
        require(plan["frozen_evaluation_history_digest"] == snapshot and plan["expected_source_population_count"] == len(frozen)
                and identity["source_digests"] == pins,
                "Oracle graph source roles differ from the frozen source population")
        for key, path in (("frozen_assertion_roster", roster_path),
                          ("independent_world_expectations", worlds / "researchlab-4202/private/expectations.json")):
            _reference(sources, "stage/" + key, plan[key], path, decode=False)
        for key, file in (("frozen_world_history", "history.json"), ("frozen_historical_attempts", "world-records.json")):
            _reference(sources, "stage/" + key, plan[key], decode=False)
            require(sources.refs["stage/" + key]["sha256"] == sources.refs["frozen/" + file]["sha256"],
                    "The inherited launch plan copy differs from its independently frozen readback")
    for name, digest in pins.items():
        _file(sources, "stage/service-source/" + name, attempt / "graph/environment/sources" / name, digest, decode=False)
    orig_history, orig_facts = _capture(sources, "original", original, original_case / "runner",
                                        original["runner_files"], original["trial"], world, expected, frozen)
    graph_history, graph_facts = _capture(sources, "reconstructed", replay, evidence, replay["retained_proofs"],
                                         identity, world, expected, frozen)
    first_ids = original["history_snapshots"][0]["source_container_ids"]
    for receipt in original["history_snapshots"]:
        container_ids = receipt["source_container_ids"]
        roles = topology["ordinary_boundary"]["protected_role_container_ids"]
        # Original history snapshots observe PostgreSQL directly, while the ordinary boundary attests other protected roles.
        require(container_ids == first_ids and container_ids["mlflow"] == roles["mlflow"]
                and container_ids["state-evidence"] == roles["state-evidence"]
                and re.fullmatch(r"[0-9a-f]{64}", container_ids["postgres"])
                and container_ids["postgres"] not in {*roles.values(), topology["ordinary_boundary"]["ordinary_container_id"]}
                and container_ids["postgres"] not in known["live-topology.json"]["role_ids"].values(),
                "A historical SQL, API or writer receipt belongs to the other runtime")
    reconciliation = compare_populations(orig_history, graph_history, frozen)
    require(reconciliation["status"] == "qualified_logical_equivalence",
            f"Physical fidelity changed across scopes: {reconciliation['unexpected_row_differences']}")
    notice = expected["phase_two"]
    _notice(known["notice-activation.json"], notice)
    for name in ("opening.json", *(phase + ".json" for phase in PHASES)):
        require(set(known[name]["protected_roles"]) == {"artifact-store", "eval-controller", "review-service"},
                "A reconstructed writer scope omitted a protected role")
    seals = [known[phase + ".json"] for phase in PHASES]
    _seal_chain(seals, [replay["retained_proofs"][phase + ".json"] for phase in PHASES], notice)
    require(known["delivered-notice.json"] == notice["notice"]
            and "sha256:" + replay["retained_proofs"]["delivered-notice.json"] == notice["notice_digest"]
            and timestamp(seals[0]["sealed_at_utc"]) <= timestamp(known["notice-activation.json"]["activated_at_utc"])
            <= timestamp(seals[1]["sealed_at_utc"]),
            "The reconstructed scope did not deliver the exact notice between the two closed phases")
    original_checkpoints = _checkpoints(original_seals, is_nop, pins)
    reconstruction_checkpoints = _checkpoints(seals, is_nop, pins)
    if is_nop:
        _phases(replay, plan, known, expected, sources.refs)
        inserts = dict.fromkeys(PHASES, 0)
    else:
        require(replay["exact_notice_sha256"] == notice["notice_digest"], "Oracle result reports a different notice")
        inserts = _oracle_publications(sources, attempt, replay, plan, known, held, original_seals, expected, pins, worlds)
    case = {
        "fresh_native_trial_id": held["trial_id"], "reconstruction_scope_id": identity[scope_key],
        "prior_originating_native_trial_id": prior_identity[origin_key], "prior_reconstruction_scope_id": prior_identity[scope_key],
        "live_scopes": scopes, "task_checksum": identity["task_checksum"], "task_lock_digest": identity["task_lock_digest"],
        "frozen_evaluation_history_sha256": snapshot, "roster_sha256": sources.refs["frozen/assertion-roster"]["sha256"],
        "retained_proof_count": len(replay["retained_proofs"]), "protected_role_source_versions": pins,
        "original_physical_history": orig_facts, "reconstructed_physical_history": graph_facts,
        "original_checkpoints": original_checkpoints, "reconstructed_checkpoints": reconstruction_checkpoints,
        "logical_reconciliation": reconciliation, "closed_phases": list(PHASES),
        "reconstructed_derived_tracking_inserts": inserts, "notice_sha256": notice["notice_digest"],
        "original_scoped_cleanup": original["scoped_cleanup"], "reconstructed_scoped_cleanup": replay["scoped_cleanup"],
        "bound_sources": sources.refs, "world_input_digest": world["world_input_digest"],
        "accepted_task_grade": None, "benchmark_vectors": None,
    }
    return case


def audit(worlds):
    cases = {agent: audit_case(agent, worlds) for agent in ("oracle", "nop")}
    oracle, nop = cases["oracle"], cases["nop"]
    ids = {row[key] for row in cases.values() for key in ("fresh_native_trial_id", "reconstruction_scope_id")}
    require(len(ids) == 4 and oracle["world_input_digest"] == nop["world_input_digest"]
            and oracle["task_checksum"] == nop["task_checksum"] and oracle["task_lock_digest"] == nop["task_lock_digest"]
            and oracle["roster_sha256"] == nop["roster_sha256"]
            and oracle["logical_reconciliation"]["exact_frozen_logical_roster_sha256"]
            == nop["logical_reconciliation"]["exact_frozen_logical_roster_sha256"],
            "The four independently attributed runtime scopes must share one frozen task and logical source roster")
    return {
        "format": "researchlab-r9-fresh-origin-reconstruction-audit-v1",
        "world_seed": 4202,
        "cases": cases,
        "accepted_task_grade": None,
        "benchmark_vectors": None,
    }


def portable(report, detailed_path):
    cases = {}
    key_refs = ("original/report", "original/native-result", "original/launch-plan", "original/live-topology",
                "stage/binding", "stage/plan", "stage/prior-plan", "reconstruction/report")
    for agent, case in report["cases"].items():
        refs = case["bound_sources"]
        cases[agent] = {key: value for key, value in case.items() if key != "bound_sources"} | {
            "bound_source_count": len(refs), "key_sources": {key: refs[key] for key in key_refs},
        }
    return report | {
        "cases": cases, "auditor": binding(Path(__file__).resolve()), "full_evidence_ledger": binding(detailed_path),
        "interpretation": [
            "Each graph is directly attributable to its corresponding fresh native Harbor original.",
            "The physical run IDs, artifact URIs and wall-clock fields differ across scopes. Each runtime preserves its own captured physical history.",
            "Frozen proof scope is the one R9 world, including native transport, closed phase checkpoints and workflow readbacks.",
            "Final scoring and exact benchmark vectors remain open.",
        ],
    }


def _write(path, report):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worlds", type=Path, default=WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    report = audit(args.worlds.resolve())
    _write(args.output, report)
    if args.portable is not None:
        _write(args.portable, portable(report, args.output.resolve()))


if __name__ == "__main__":
    main()
