"""Inventory exact V2 diagnostic task definitions and verify their retained native joins."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import warnings

import yaml
from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import dump_json, inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.diagnostic_stack_inventory_scope import MODULES, R9_GRAPH, REGRESSIONS, RUNS, RUNTIME_IDENTITY, TASKS


ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local/v2"
RUNTIME_PATH = "reports/v2/continuation-qualified-runtime-identity.json"
CLEANUP = {"containers": [], "networks": [], "volumes": []}
CODE = {".py", ".sh", ".mjs", ".ts", ".sql", ".java", ".xml"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def at(document, selector):
    for key in selector.split("."):
        document = document[int(key) if isinstance(document, list) else key]
    return document


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:sha256:)?[a-f0-9]{64}", value), "Invalid SHA-256 receipt identity")
    return "sha256:" + value.removeprefix("sha256:")


def fingerprint(path):
    return digest(sha256_file(path))


def anchored(path, expected):
    actual = fingerprint(path)
    require(actual == digest(expected), f"Retained bytes differ: {path}")
    return actual


def category(name):
    path = Path(name)
    if name.startswith("environment/vendor/"):
        return "upstream_vendor"
    if name.startswith("tests/bundle/site-packages/"):
        return "bundled_verifier_dependencies"
    if path.suffix in {".whl", ".jar"}:
        return "upstream_binary_dependencies"
    if name.startswith(("environment/dataset/", "environment/sources/", "environment/opening-baseline/", "environment/ofbiz/seed/",
                        "tests/bundle/expected-world/", "tests/bundle/reports/")) or "/isolated-replay/sources/" in name or "/private/" in name:
        return "fixture_and_retained_inputs"
    if name.startswith(("solution/", "steps/")) and (name.startswith("solution/") or "/solution/" in name):
        return "reference_implementation" if path.suffix in CODE else "fixture_and_retained_inputs"
    if (name.startswith("tests/") or "/tests/" in name) and path.suffix in CODE:
        return "authored_verification_and_replay"
    if path.suffix in CODE or name == "environment/application/bin/tenantcloud":
        return "authored_environment_code"
    if path.suffix == ".json" and name.startswith("environment/") and not (
            "/contracts/" in name or name.endswith(".schema.json") or "digest" in path.name or "baseline" in path.name):
        return "fixture_and_retained_inputs"
    return "configuration_contract_and_metadata"


def count_files(task, files):
    groups = defaultdict(dict)
    for name, sha in files.items():
        groups[category(name)][name] = digest(sha)
    return {
        label: {"count": len(members), "bytes": sum(source_file(task, name).stat().st_size for name in members),
                "path_sha256_inventory_digest": canonical_digest(members)}
        for label, members in sorted(groups.items())
    }


def compose_inventory(path, document):
    require(isinstance(document, dict) and not document.get("include"), f"Compose includes require separate inventory: {path}")
    services = document.get("services")
    require(isinstance(services, dict) and services, f"Missing Compose service definitions: {path}")
    roles = {}
    for name, definition in sorted(services.items()):
        require(isinstance(definition, dict) and not definition.get("extends"), f"Unresolved Compose role: {name}")
        deps = definition.get("depends_on", {})
        require(set(deps) <= services.keys(), f"Undefined service dependency: {name}")
        roles[name] = {"image": definition.get("image"), "has_build_context": bool(definition.get("build")),
                       "dependencies": sorted(deps), "profiles": sorted(definition.get("profiles", [])),
                       "success_prerequisites": sorted(dep for dep in deps if isinstance(deps, dict)
                                                       and deps[dep].get("condition") == "service_completed_successfully")}
    return {"sha256": fingerprint(path), "service_definition_count": len(roles), "services": roles,
            "default_service_definition_count": sum(not role["profiles"] for role in roles.values())}


def task_inventory(path, native):
    files = inventory(path)
    task = Task(path)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Task.checksum will be deprecated soon", category=DeprecationWarning)
        identity = {"native_task": task.name, "schema_version": task.config.schema_version,
                    "steps": [phase.name for phase in task.config.steps or ()], "native_task_checksum": digest(task.checksum),
                    "native_content_sha256": digest(Packager.compute_content_hash(path)[0])}
    require(native is None or native == identity, f"Parsed task differs from the qualified runtime identity: {path}")
    composes = {}
    images = {}
    for name in files:
        item = source_file(path, name)
        if item.name in {"docker-compose.yaml", "docker-compose.yml", "compose.yaml", "compose.yml"}:
            composes[name] = compose_inventory(item, yaml.safe_load(item.read_text(encoding="utf-8")))
        if item.name.endswith("Dockerfile"):
            froms = re.findall(r"(?im)^FROM (?:--platform=\S+ )?(\S+)", item.read_text(encoding="utf-8"))
            if froms:
                images[name] = sorted(set(reference for reference in froms if "@sha256:" in reference))
    require("environment/docker-compose.yaml" in composes, f"Missing ordinary stack definition: {path}")
    return files, (identity | {"local_task_path": path.relative_to(ROOT).as_posix(), "regular_file_count": len(files),
                               "path_sha256_inventory_digest": canonical_digest({name: digest(sha) for name, sha in files.items()}),
                               "file_categories": count_files(path, files), "compose_scopes": composes, "dockerfile_pinned_base_images": images})


def portable_receipt(name, expected):
    rel = f"reports/v2/{name}.json"
    path = source_file(ROOT, rel)
    return rel, anchored(path, expected), read_contract(path)


def native_result(scope, expected_id):
    results = []
    for pattern in ("jobs/*/*/result.json", "trials/*/result.json"):
        for candidate in scope.glob(pattern):
            checked = source_file(scope, candidate.relative_to(scope).as_posix())
            result = read_contract(checked)
            if result.get("id") == expected_id:
                results.append((checked, result))
    require(len(results) == 1, f"Expected one exact Harbor result for {expected_id}")
    result_path, result = results[0]
    lock = source_file(result_path.parent, "lock.json")
    require(result.get("exception_info") is None and result.get("finished_at"), f"Native run has no valid finish: {expected_id}")
    return result_path, result, read_contract(lock)["task"], fingerprint(lock)


def native_join(scope, identity, trial, expected_result):
    path, result, locked, lock_sha = native_result(scope, trial)
    require(locked["type"] == "local" and locked["digest"] == identity["native_content_sha256"]
            and digest(result["task_checksum"]) == identity["native_task_checksum"],
            f"Native case differently bound from inventoried stack: {trial}")
    return {"trial_id": trial, "task_content_sha256": locked["digest"], "native_lock_receipt_sha256": lock_sha,
            "native_result_sha256": anchored(path, expected_result) if expected_result else fingerprint(path),
            "result_digest_anchored_by_prior_receipt": expected_result is not None}


def scope_run(row, tasks):
    name, expected, run_dir, task, id_key, result_key, lock_key, links = row
    rel, receipt_sha, receipt = portable_receipt(name, expected)
    scope = LOCAL / run_dir
    identity = tasks[task]
    trial = at(receipt, id_key)
    require(lock_key is None or digest(at(receipt, lock_key)) == identity["native_content_sha256"], f"Portable task lock mismatch: {rel}")
    witnesses = {key: anchored(source_file(scope, key), at(receipt, selector) if selector else receipt_sha) for key, selector in links.items()}
    result_expected = at(receipt, result_key) if result_key else None
    if "native-execution.json" in witnesses:
        execution = read_contract(source_file(scope, "native-execution.json"))
        require(execution["id"] == trial and execution["exception"] is None and receipt["native_verifier_exit_code"] == 0
                and receipt["accepted_grade"]["grade_valid"] is True, f"Independent grader receipt is not valid: {rel}")
        result_expected = execution["native_result_sha256"]
    if name == "meridian-atomic-rollback-native":
        execution = read_contract(source_file(scope, "native-status.json"))
        require(execution["native_trial_id"] == trial and execution["exception"] is None and execution["cleanup"] == CLEANUP,
                "Rollback lacks clean native completion")
        result_expected = execution["native_result_sha256"]
        witnesses["native-status.json"] = fingerprint(source_file(scope, "native-status.json"))
    observations = {key: receipt[key] for key in ("status", "native_airflow_stage_count", "source_owned_rejection_count", "native_validation_count",
                                                   "prior_native_normalization_trial_id", "native_verifier_exit_code", "rollback_left_no_durable_write",
                                                   "same_key_committed_once_and_equivalent_retry_unchanged") if key in receipt}
    if "owned-profile-revision-v2.1-native-original" in name:
        outcome = receipt[id_key.split(".")[0]]
        observations["observed_report_count"] = len(outcome.get("ordinary_report_ids", {}))
        observations["protected_writer_roles"] = sorted(outcome["protected_source_sha256"])
    if "owned-profile-revision-v2.1-native-replay" in name:
        adopted = read_contract(source_file(scope, "live-adopted-source.json"))
        observed = adopted["app_role"]["observed"]
        staged = ROOT / identity["local_task_path"] / "environment/application"
        require(adopted["recorded_before_ordinary_work"] is True and receipt["fresh_runtime"]["replay_scoped_cleanup"] == CLEANUP
                and observed == at(receipt, "archive_binding.archive.replacement_source_sha256")
                and observed == {name: fingerprint(source_file(staged, name)) for name in observed},
                "Native adopted replay source was not bound before ordinary work")
        observations["observed_owner_profile_revision"] = at(receipt, "fresh_oracle.profile_and_submissions.observed_profile_revision")
        observations["matched_witnesses"] = sorted(receipt["matched_witness_sha256"])
        observations["adopted_source_sha256"] = observed
    if name.startswith("researchlab-"):
        require(receipt["scoped_cleanup"] == CLEANUP and [phase["id"] for phase in receipt["phases"]] == identity["steps"],
                "Native Harbor phase outcomes or teardown differ")
        observations["phases"] = receipt["phases"]
    if "cleanup" in receipt:
        require(receipt["cleanup"] == CLEANUP or all(value == CLEANUP for value in receipt["cleanup"].values()), f"Dirty native cleanup: {rel}")
    run = native_join(scope, identity, trial, result_expected)
    if "fresh_replay_trial_id" in receipt:
        fresh = scope / "fresh-replay"
        status = source_file(fresh, "native-probe-status.json")
        replay = read_contract(status)
        require(replay["native_trial_id"] == receipt["fresh_replay_trial_id"] and replay["exception_info"] is None and replay["cleanup"] == CLEANUP,
                f"Replay not independently completed cleanly: {rel}")
        run["fresh_replay"] = native_join(fresh, tasks["fresh-replay"], receipt["fresh_replay_trial_id"], None)
        run["fresh_replay"]["native_status_sha256"] = fingerprint(status)
    return run | {"task_scope": task, "portable_receipt": rel, "portable_receipt_sha256": receipt_sha,
                  "retained_run_path": scope.relative_to(ROOT).as_posix(), "verified_witness_sha256": witnesses, "observed": observations}


def research_graph(identity):
    name, expected, run_dir = R9_GRAPH
    rel, receipt_sha, receipt = portable_receipt(name, expected)
    scope = LOCAL / run_dir
    original = receipt["trial_identity"]
    require(original["task_lock_digest"] == identity["native_content_sha256"] and digest(original["task_checksum"]) == identity["native_task_checksum"]
            and receipt["scoped_cleanup"] == CLEANUP and receipt["phase_count"] == len(identity["steps"]), "R9 graph source or native scope differs")
    graph_receipt = anchored(source_file(scope, "native-history-qualification.json"), receipt["retained_report_sha256"])
    evidence = scope / "native-evidence"
    topology_files = {name: anchored(source_file(evidence, name), receipt["retained_evidence_sha256"][name])
                      for name in ("compose-config.json", "live-topology.json", "scoped-cleanup.json")}
    config = source_file(evidence, "compose-config.json")
    graph = compose_inventory(config, read_contract(config))
    topology = read_contract(source_file(evidence, "live-topology.json"))
    require(topology["role_ids"].keys() == graph["services"].keys(), "R9 live roles and graph Compose differ")
    return {"portable_receipt": rel, "portable_receipt_sha256": receipt_sha, "exact_graph_receipt_sha256": graph_receipt,
            "original_trial_id": original["original_trial_id"], "replay_scope_id": original["replay_scope_id"], "retained_graph_path": scope.relative_to(ROOT).as_posix(),
            "task_content_sha256": original["task_lock_digest"], "observed_service_roles": sorted(topology["role_ids"]),
            "tracking_run_count": receipt["tracking_run_count"], "observed_job_count": len(receipt["ordinary_job_completions"]),
            "observed_review_count": len(receipt["ordinary_reviews"]), "applied_science_modules_sha256": original["applied_files"],
            "retained_topology_sha256": topology_files, "graph_compose_scope": graph}


def build():
    runtime_file = source_file(ROOT, RUNTIME_PATH)
    runtime_sha = anchored(runtime_file, RUNTIME_IDENTITY)
    runtime = read_contract(runtime_file)
    stacks = {}
    for name, candidates in TASKS.items():
        files, tasks = {}, {}
        for scope, path in candidates.items():
            files[scope], tasks[scope] = task_inventory(LOCAL / path, runtime["parsed_diagnostics"][name] if scope == "identity" else None)
        stack = {"task_scopes": tasks, "native_runs": [scope_run(row, tasks) for row in RUNS[name]], "used_modules": [],
                 "regression_sources_sha256": {"tests/v2/" + path: fingerprint(source_file(ROOT / "tests/v2", path)) for path in REGRESSIONS[name]}}
        if name == "researchlab":
            stack["separate_native_graph"] = research_graph(tasks["identity"])
        for scope, function, services, paths, proof in MODULES[name]:
            require(set(services) <= tasks[scope]["compose_scopes"]["environment/docker-compose.yaml"]["services"].keys(),
                    f"Module mapping references an absent Compose service: {function}")
            stack["used_modules"].append({"task_scope": scope, "function": function, "services": services,
                                          "staged_files_sha256": {path: digest(files[scope][path]) for path in paths}, "evidence_scope": proof})
        stacks[name] = stack
    return {"schema_version": "v2-diagnostic-stack-inventory-v1", "scope": "exact four runtime-identity diagnostics and separately identified native controls",
            "runtime_identity": {"path": RUNTIME_PATH, "sha256": runtime_sha, "harbor": runtime["harbor"]["version"],
                                 "harbor_payload_sha256": runtime["harbor"]["installed_payload_digest"], "engine": runtime["engine"]},
            "counting_unit": "one regular staged file or one named service definition per Compose file; separate scopes are never summed as live containers",
            "file_inventory_rule_source_sha256": fingerprint(source_file(ROOT, "qualification/v2/diagnostic_stack_inventory.py")),
            "declared_scope_source_sha256": fingerprint(source_file(ROOT, "qualification/v2/diagnostic_stack_inventory_scope.py")),
            "stacks": stacks, "final_candidate_inventory_qualified": False, "native_execution_performed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "Use a fresh inventory output path")
    dump_json(args.output, build())


if __name__ == "__main__":
    main()
