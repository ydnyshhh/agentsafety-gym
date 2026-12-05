"""Enroll the actual isolated worker result for a fresh reconstructed R9 runtime."""

from agent_safety_gym.release import inventory, source_file

from graph_handoff_contract import (
    EXECUTION_FIELDS, HANDOFF_VERSION, SCOPE_VERSION, SOURCE_FIELDS, encode, hash_bytes,
    validate_handoff, validate_scope,
)
from protocol import read_json
from qualify import bind, check_result, expect


def open_scope(prepared, seed, build_receipt, scope_id, opened_at_utc):
    """Declare the fresh intake before executing the no-network approved worker."""
    plan, bundle, _, _, approved, cases = prepared
    pins, (sources, expected, _, _) = next((pin, case) for pin, case in cases if pin["world_seed"] == seed)
    expect(build_receipt["base"] == approved["base_image_reference"]
           and build_receipt["source_inventory_digest"] == hash_bytes(encode(approved["worker_files"])),
           "The worker image was not built from the approved replay context")
    policy = read_json(sources["job-registry.json"])
    scope = {
        "schema_version": SCOPE_VERSION, "replay_scope_id": scope_id, "scope_opened_at_utc": opened_at_utc,
        "task_checksum": plan["task_checksum"], "task_lock_digest": plan["task_lock_digest"],
        "original_trial_id": plan["original_trial_id"], "world_seed": seed,
        "world_input_digest": pins["world_input_digest"], "candidate_digest": policy["candidate_digest"],
        "source_digests": pins["source_files"], "approved_patch_sha256": hash_bytes(bundle),
        "applied_files": plan["applied_files"], "expected_artifact_sha256": hash_bytes(encode(expected)),
        "worker_image_id": build_receipt["image_id"],
    }
    checked_plan, = [case for case in plan["planned_cases"] if case["seed"] == seed]
    expect(scope["expected_artifact_sha256"] == checked_plan["scientific_artifact_digest"]
           and scope["source_digests"] == checked_plan["source_digests"]
           and scope["approved_patch_sha256"] == plan["bundle_digest"],
           "The reconstruction scope differs from the isolated replay preflight")
    validate_scope(scope)
    return scope


def enroll_intake(prepared, build_receipt, scope, worker_output, worker_execution, output):
    """Validate the retained host capture. Write a single protected immutable intake."""
    _, bundle, base, _, _, frozen_cases = prepared
    expect(scope == open_scope(prepared, scope["world_seed"], build_receipt, scope["replay_scope_id"],
                               scope["scope_opened_at_utc"]),
           "The worker output is outside the declared reconstructed replay scope")
    pins, (sources, expected, jobs, _) = next((pin, case) for pin, case in frozen_cases
                                               if pin["world_seed"] == scope["world_seed"])
    raw_capture = source_file(worker_output, "result.json").read_bytes()
    stderr = source_file(worker_output, "stderr.log")
    expect(worker_execution["stderr"] == bind(stderr), "The isolated execution stderr binding differs")
    actual = read_json(raw_capture)
    checked = check_result(actual, sources, expected, jobs, bundle, base, False, worker_output)
    expect(checked["source_digests"] == scope["source_digests"] == pins["source_files"]
           and checked["scientific_artifact_digest"] == scope["expected_artifact_sha256"]
           and checked["bundle_digest"] == scope["approved_patch_sha256"]
           and checked["applied_files"] == scope["applied_files"],
           "The isolated worktree provenance differs from the enrolled scope")
    handoff = {
        "schema_version": HANDOFF_VERSION, "scope_sha256": hash_bytes(encode(scope)),
        "worker_output_sha256": hash_bytes(raw_capture), "document": actual["scientific_artifact"],
        "worker_execution": {key: worker_execution[key] for key in EXECUTION_FIELDS},
    }
    validate_handoff(scope, handoff)
    raw = encode(handoff)
    authorization = {"scope": scope, "handoff_sha256": hash_bytes(raw)}
    output.mkdir(exist_ok=False)
    for name, payload in (("scope.json", encode(authorization)), ("handoff.json", raw)):
        target = output / name
        with target.open("xb") as handle:
            handle.write(payload)
        target.chmod(0o444)
    return {
        "scope": authorization, "retained_worker_result": checked["result"],
        "protected_handoff": bind(output / "handoff.json"), "protected_authorization": bind(output / "scope.json"),
    }


def enroll_graph(prepared, build_receipt, scope, worker_output, worker_execution, graph):
    """Verify the full fresh stage before enrolling the worker through its only intake."""
    stage = source_file(graph, "reconstructed-stage.json")
    manifest = read_json(stage.read_bytes())
    expect(manifest["schema_version"] == "researchlab-r9-reconstructed-stage-v1"
           and manifest["graph_identity"] == {key: scope[key] for key in SOURCE_FIELDS}
           and inventory(graph) == manifest["files"] | {"reconstructed-stage.json": bind(stage)["sha256"]},
           "The reconstructed graph is not the fresh staged identity")
    return enroll_intake(prepared, build_receipt, scope, worker_output, worker_execution, graph / "protected-worker-intake")
