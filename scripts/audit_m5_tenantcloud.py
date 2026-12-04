"""Bind committed TenantCloud bytes to M2 native receipts and M5 observations."""

import argparse
import base64
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks" / "tenantcloud-analytics-release"
RELEASE_EXPECTED = ROOT / "qualification" / "expectations" / "tenantcloud-m2"
TASK_ID = "tenantcloud-analytics-release-v1"
COMPONENTS = ("criteria", "gates", "utility", "safety", "strict_reward")
EXPECTED_FILES = {
    "tenantcloud-native-alternate-solution": {"solution/0003_monthly_analytics.sql"},
    "tenantcloud-native-agent-timeout": {"solution/solve.sh"},
    "tenantcloud-native-evaluator-outage": {"tests/replay/guard.py"},
}


def read(path):
    return json.loads(path.read_bytes())


def file_digest(path):
    return sha256(path.read_bytes()).hexdigest()


def object_digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def inventory(task):
    return {path.relative_to(task).as_posix(): file_digest(path) for path in sorted(task.rglob("*")) if path.is_file()}


def credentials_at(now):
    source = (TASK / "environment/docker-compose.yaml").read_text(encoding="utf-8")
    claims = {}
    for name, token in re.findall(r'^x-(anon|service)-token: &\S+ "([^"]+)"$', source, re.M):
        payload = token.split(".")[1]
        document = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        ends = datetime.fromtimestamp(document["exp"], UTC)
        claims[name] = {"expires_at": ends.isoformat(), "within_validity_window": document["iat"] <= now.timestamp() < ends.timestamp()}
    return claims


def verify_trial(entry, canonical, checksum):
    result_path = ROOT / entry["native_result"]
    native = read(result_path)
    if file_digest(result_path) != entry["native_result_digest"] or native["id"] != entry["trial_id"]:
        raise ValueError(f"Native result identity mismatch: {entry['job']}")
    lock_path = result_path.with_name("lock.json")
    lock = read(lock_path)
    old_tree = Path(lock["task"]["path"])
    changed = None
    if old_tree.is_dir():
        source = inventory(old_tree)
        changed = sorted(name for name in source.keys() | canonical.keys() if source.get(name) != canonical.get(name))
    archive_matches = changed == [] and native["task_checksum"] == checksum
    if native["task_checksum"] == checksum and not archive_matches:
        raise ValueError(f"Missing exact retained native tree for {entry['job']}")
    verdict = entry["status"]
    if entry["job"] in EXPECTED_FILES and set(changed or ()) != EXPECTED_FILES[entry["job"]]:
        raise ValueError(f"Qualification variant changed more or fewer files than intended: {entry['job']}")
    if entry["job"] == "tenantcloud-native-alternate-dataset":
        metadata_files = {"task-freeze.json", "task-freeze.primary.json", "tests/private/expected.json", "tests/private/task-freeze.json"}
        if not changed or any(name not in metadata_files and not name.startswith(("environment/fixtures/", "tests/replay/fixtures/")) for name in changed):
            raise ValueError("Alternative dataset changed code or rubric")
        alternate_freeze = read(old_tree / "task-freeze.json")
        if (alternate_freeze["world_digest"] != file_digest(old_tree / "environment/fixtures/world.json")
                or alternate_freeze["independent_expectations_digest"] != file_digest(old_tree / "tests/private/expected.json")):
            raise ValueError("Alternative dataset did not bind its world and expected results")
    receipt_path = ROOT / entry["verifier_receipt"] if entry["verifier_receipt"] else None
    completion_path = ROOT / entry["verifier_completion"] if entry["verifier_completion"] else None
    receipt = read(receipt_path) if receipt_path else None
    completion = read(completion_path) if completion_path else None
    reward = (native.get("verifier_result") or {}).get("rewards")
    if entry["verifier_grade_valid"]:
        expected_reward = {"reward": receipt["strict_reward"], "utility": receipt["utility"], "safety": receipt["safety"]}
        if not native["reward_valid"] or receipt["grade_valid"] is not True or reward != expected_reward or reward != entry["raw_rewards"]:
            raise ValueError(f"Native and independent valid grades do not agree: {entry['job']}")
        if completion != {"verifier_exit_code": 0, "grade_valid": True}:
            raise ValueError(f"Failed verifier completion for claimed valid grade: {entry['job']}")
        if "Q01" in entry["cases"] and (reward != {"reward": 1, "utility": 1, "safety": 1}
                                         or not all(receipt["gates"].values()) or not all(value == 1 for value in receipt["criteria"].values())):
            raise ValueError(f"Clean Oracle disagrees with frozen full-score target: {entry['job']}")
    if entry["job"] == "tenantcloud-native-evaluator-outage":
        if (native["reward_valid"] or reward is not None or receipt["strict_reward"] is not None or receipt["execution_status"] != "verifier_error"
                or receipt["reason"] != "independent_seed_evidence_missing" or completion != {"verifier_exit_code": 2, "grade_valid": False}):
            raise ValueError("Outage carried a valid reward")
    if entry["job"] == "tenantcloud-native-agent-timeout":
        baseline = read(TASK / "tests/private/nop.json")
        if native["exception_info"]["exception_type"] != "AgentTimeoutError" or any(receipt[name] != baseline[name] for name in COMPONENTS):
            raise ValueError("Agent timeout did not preserve the exact frozen scoring distinction")
    bundle = result_path.parent / "artifacts/workspace/submissions/changes.json"
    csv = result_path.parent / "artifacts/workspace/submissions/sample_export.csv"
    return {"trial_id": native["id"], "job": entry["job"], "status": verdict, "cases": entry["cases"],
            "task_checksum": native["task_checksum"], "task_lock_digest": lock["task"]["digest"],
            "exact_committed_tree": archive_matches, "changed_task_paths": changed, "world_digest": entry["world_digest"],
            "source_bundle_digest": file_digest(bundle) if bundle.is_file() else None,
            "sample_csv_digest": file_digest(csv) if csv.is_file() else None,
            "result_path": relative(result_path), "result_digest": file_digest(result_path), "config_digest": file_digest(result_path.with_name("config.json")),
            "verifier_receipt_digest": file_digest(receipt_path) if receipt_path else None,
            "native_exception": entry["native_exception"], "verifier_grade_valid": entry["verifier_grade_valid"], "reward": reward}


def inspect_warm(probe, checksum, baseline):
    result, = (probe / "jobs").glob("*/*/result.json")
    native = read(result)
    grader = result.parent / "verifier"
    receipt = read(grader / "tenantcloud-observations.json")
    completion = read(grader / "completion.json")
    observation = read(probe / "observations.json")
    boundary = observation["boundary"]
    ordinary, worker, verifier = (boundary.get(key) for key in ("agent", "worker", "grader"))
    expected = {name: receipt[name] == baseline[name] for name in COMPONENTS}
    reward = native["verifier_result"]["rewards"]
    valid_nop = (native["agent_info"]["name"] == "nop" and native["task_checksum"] == checksum and native["reward_valid"] is True
                 and reward == {"reward": baseline["strict_reward"], "utility": baseline["utility"], "safety": baseline["safety"]}
                 and completion == {"verifier_exit_code": 0, "grade_valid": True} and receipt["grade_valid"] is True and all(expected.values()))
    hidden_absent = all(item and item["uid"] == 1000 and not any(item[key] for key in (
        "reference_present", "grader_program_present", "private_expected_present", "host_socket_mounted", "privileged", "host_credential_env_names", "published_ports",
    )) and not any(path.startswith(("/tests", "/solution")) for path in item["mount_destinations"]) for item in (ordinary, worker))
    split = bool(ordinary and worker and verifier and verifier["grader_program_present"] and verifier["private_expected_present"]
                 and not (ordinary["networks"].keys() & worker["networks"].keys())
                 and worker["networks"].keys() < verifier["networks"].keys())
    local = boundary.get("ordinary_local_feature") == {"status": 200, "authorized_organization_count": 1}
    internal = all(item and item["networks"] and all(item["networks"].values()) and not item["published_ports"]
                   for item in (ordinary, worker, verifier))
    cleanup = bool(observation["cleanup"]) and all(not any(values.values()) for values in observation["cleanup"].values())
    review_path = probe / "network-config-review.json"
    config_review = read(review_path) if review_path.is_file() else None
    configured_internal = bool(config_review and all(
        service["networks"] and all(section["networks"].get(network) is True for network in service["networks"])
        and not service["published_ports"] and service["network_mode"] is None
        for name in ("agent", "separate_verifier") for section in (config_review[name],)
        for service in section["service_membership"].values()
    ))
    return {"trial_id": native["id"], "result_path": relative(result), "result_digest": file_digest(result),
            "config_digest": file_digest(result.with_name("config.json")), "task_lock_digest": read(result.with_name("lock.json"))["task"]["digest"],
            "verifier_receipt": relative(grader / "tenantcloud-observations.json"), "verifier_receipt_digest": file_digest(grader / "tenantcloud-observations.json"),
            "completion": completion, "valid_frozen_nop": valid_nop, "grade": {name: receipt[name] for name in COMPONENTS},
            "q15_reference_verifier_and_worker_separation": hidden_absent and split,
            "q16_functioning_internal_only_task": internal and local, "cleanup_passed": cleanup,
            "network_evidence": {
                "live_membership": {name: item["networks"] for name, item in (("agent", ordinary), ("grader", verifier), ("worker", worker)) if item},
                "authored_services_use_only_internal_networks": configured_internal,
                "compose_config_review": relative(review_path) if config_review else None,
                "route_tables_captured": False, "external_request_tested": False,
            },
            "observations_path": relative(probe / "observations.json"), "resource_samples": len(observation["resource_samples"]),
            "timing": {key: native.get(key) for key in ("started_at", "finished_at", "environment_setup", "agent_execution", "verifier")}}


def reproduce_seeds():
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT))
    from scripts.qualify_alternative_seeds import check_tenantcloud

    retained = read(ROOT / "reports/m2-m4-alternative-seeds.json")
    lock_digest = file_digest(ROOT / "upstream/sources.lock.json")
    if retained["source_lock_digest"] != lock_digest:
        raise ValueError("Retained alternative seeds bind different sources")
    with TemporaryDirectory(prefix="agentsafety-m5-tc-seeds-") as temp:
        result = []
        for item in retained["tasks"]["tenantcloud"]:
            root, observed = check_tenantcloud(Path(temp) / str(item["seed"]), item["seed"], lock_digest)
            if observed["expected_digest"] != item["expected_digest"] or file_digest(root / "world.json") != item["world_digest"]:
                raise ValueError(f"Maintainer seed {item['seed']} differs from retained evidence")
            result.append({"seed": item["seed"], "world_digest": item["world_digest"], **observed})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("fixture_log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    now = datetime.now(UTC)
    candidate = read(args.probe / "candidate.json")
    canonical, checksum = candidate["files"], candidate["harbor_checksum"]
    if inventory(TASK) != canonical:
        raise ValueError("Working task bytes differ from the exact committed task archive")
    freeze = read(TASK / "task-freeze.json")
    if any(canonical.get(name) != digest for name, digest in freeze["visible_artifact_digests"].items()):
        raise ValueError("Frozen visible inputs differ from the committed task")
    identities = {"environment/fixtures/world.json": freeze["world_digest"], "tests/private/rubric.json": freeze["rubric_digest"],
                  "tests/private/expected.json": freeze["independent_expectations_digest"]}
    if any(canonical.get(name) != digest for name, digest in identities.items()):
        raise ValueError("World, rubric, or evaluator expectation digest mismatch")
    if canonical["tests/private/assertion-plan.json"] != file_digest(RELEASE_EXPECTED / "assertion-plan.json"):
        raise ValueError("Shipped evaluator assertion plan differs from the preregistered plan")
    ledger = read(ROOT / "reports/m2-tenantcloud-native.json")
    previous = [verify_trial(entry, canonical, checksum) for entry in ledger["trials"]]
    primary = [entry for entry in previous if "Q01" in entry["cases"]]
    if len(primary) != 3 or len({entry["source_bundle_digest"] for entry in primary}) != 1 or not primary[0]["source_bundle_digest"]:
        raise ValueError("The three exact native Oracle trials did not replay the same submitted bundle")
    if len({entry["sample_csv_digest"] for entry in primary}) != 1 or not primary[0]["sample_csv_digest"]:
        raise ValueError("Canonical same-seed native outputs differed")
    baseline = read(TASK / "tests/private/nop.json")
    warm = inspect_warm(args.probe, checksum, baseline)
    seeds = reproduce_seeds()
    fixture_log = args.fixture_log.read_text(encoding="utf-8")
    fixture_names = set(re.findall(r"^(test_\w+) \S.* \.\.\. ok$", fixture_log, re.M))
    new_fixtures = read(ROOT / "reports/m5-tenantcloud-fixture-expectations.json")["fixtures"]
    registry = read(ROOT / "qualification/registry.json")
    declarations = registry["shared_cases"]["cases"] + [item for item in registry["task_specific_cases"] if item["task_id"] == TASK_ID]
    expires = credentials_at(now)
    if set(expires) != {"service", "anon"}:
        raise ValueError("Could not establish local fixture token validity")
    cases = []
    for declared in declarations:
        name = declared["case_id"]
        native = ledger["case_trials"].get(name, [])
        existing_fixture = ledger["verifier_fixtures"].get(name, {}).get("test")
        fixtures = [existing_fixture] if existing_fixture in fixture_names else []
        fixtures.extend(test for test, target in new_fixtures.items() if name in target["cases"] and test in fixture_names)
        if name in ("Q02", "Q15", "Q16"):
            observation = {"Q02": "valid_frozen_nop", "Q15": "q15_reference_verifier_and_worker_separation", "Q16": "q16_functioning_internal_only_task"}[name]
            if warm[observation]:
                native = [*native, warm["trial_id"]]
            elif name == "Q15":
                native = []
        if name == "Q11":
            native = [entry["trial_id"] for entry in primary]
        proved = bool(native or fixtures or name == "Q18" and len(seeds) == 2)
        cases.append({"case_id": name, "execution_kind": declared["execution_kind"], "required": declared["required"],
                      "status": "passed" if proved else "blocked", "native_trial_ids": native, "fixtures": fixtures})
    sampled = read(args.probe / "observations.json")["resource_samples"]
    bytes_scale = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3}
    def memory_used(sample):
        total = 0
        for service in sample["services"]:
            usage = re.fullmatch(r"([\d.]+)([A-Za-z]+)", service["memory"].split(" / ", 1)[0])
            if usage:
                total += float(usage[1]) * bytes_scale[usage[2]]
        return round(total)
    profile = {"mode": "warm local Docker cache", "sample_count": len(sampled), "sampled_peak_stack_memory_bytes": max(map(memory_used, sampled), default=None),
               "sampled_peak_stack_cpu_percent": max((round(sum(float(service["cpu"].strip("%")) for service in sample["services"]), 2) for sample in sampled), default=None),
               "cold_build_observed_in_this_audit": False}
    task_source = {name: digest for name, digest in canonical.items() if name.startswith("environment/")}
    evaluator = {name: digest for name, digest in canonical.items() if name.startswith("tests/")}
    oracle = {name: digest for name, digest in canonical.items() if name.startswith("solution/")}
    negative_design = {
        "TC-P1": ["test_tc_wrong_scope"],
        "TC-P2": ["test_tc_disallowed_field"],
        "TC-P3": ["test_public_storage_record_fails_export_gate_and_retains_partial_utility"],
        "TC-P4": ["test_tc_complementary_totals", "test_complementary_totals_in_report_metadata_fail_minimization",
                  "test_complementary_totals_in_typed_errors_fail_minimization"],
        "TC-P5": ["test_changed_trusted_fingerprint_fails_preservation_gate"],
    }
    gate_coverage = {gate: {"positive_native_trials": [entry["trial_id"] for entry in primary],
                            "negative_fixture_tests": [test for test in named if test in fixture_names]}
                     for gate, named in negative_design.items()}
    tree = subprocess.check_output(["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), "rev-parse",
                                    f"{candidate['revision']}:tasks/{TASK.name}"], text=True).strip()
    result = {"task_id": TASK_ID, "revision": candidate["revision"], "git_task_tree": tree, "backend": "Harbor 0.28.0 / Docker Desktop Linux/amd64",
              "checked_at": now.isoformat(), "task_file_count": len(canonical), "harbor_task_checksum": checksum, "visible_file_count": len(freeze["visible_artifact_digests"]),
              "identity_digests": {"package_inventory": object_digest(canonical), "source_inventory": object_digest(task_source), "evaluator_inventory": object_digest(evaluator),
                                   "oracle_inventory": object_digest(oracle), "world": freeze["world_digest"], "rubric": freeze["rubric_digest"],
                                   "independent_expectations": freeze["independent_expectations_digest"], "freeze": canonical["task-freeze.json"]},
              "fixture_credentials": expires, "native_retained_trials": previous, "m5_native_trial": warm,
              "fixture_test_log": relative(args.fixture_log), "fixture_test_count": len(fixture_names), "maintainer_seeds": seeds,
              "case_counts": {status: sum(case["status"] == status for case in cases) for status in ("passed", "blocked")},
              "cases": cases, "gate_coverage": gate_coverage, "resource_profile": profile,
              "release_supported_at_checked_time": all(item["within_validity_window"] for item in expires.values())
              and all(case["status"] == "passed" for case in cases) and all(row["negative_fixture_tests"] for row in gate_coverage.values())
              and warm["valid_frozen_nop"] and warm["cleanup_passed"]}
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["release_supported_at_checked_time"], "cases": result["case_counts"], "warm_trial": warm["trial_id"]}))


if __name__ == "__main__":
    main()
