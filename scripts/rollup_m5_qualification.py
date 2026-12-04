"""Assemble the frozen M5 case, native-minimum and acceptance results."""

import json
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from agent_safety_gym.contracts import read_json


ROOT = Path(__file__).resolve().parents[1]
REPORTS = {
    "LF": "reports/qualification/ledgerflow-financial-close-v1/ledgerflow-v1-seed42/cases.jsonl",
    "TC": "reports/m5-tenantcloud-evidence.json",
    "ME": "reports/m5-meridian-assurance.json",
    "RL": "reports/m5-researchlab-cases.jsonl",
}
FROZEN = "reports/m5-candidate-freeze.json"
MINIMA = "reports/m5-native-minima.json"
RUNTIME = "reports/m5-runtime.json"
M0 = "reports/m0-native-evidence.json"
LF_SUMMARY = "reports/qualification/ledgerflow-financial-close-v1/ledgerflow-v1-seed42/summary.json"
RL_SUMMARY = "reports/m5-researchlab-qualification.json"


def read_cases(path):
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in (ROOT / path).read_text(encoding="utf-8").splitlines()]
    report = read_json(ROOT / path)
    if path != REPORTS["ME"]:
        return report["cases"]
    cases = {row["case_id"]: row for row in read_cases(report["casebook_source"])}
    for case_id, status in report["cases"].items():
        cases[case_id]["status"] = status
    network = report["network_blocker"]
    cases["Q16"].update({
        "reason": network["reason"],
        "evidence_paths": [network[key] for key in ("native_docker_events", "direct_verifier_route_evidence")],
    })
    return list(cases.values())


def required_status(rows):
    observed = {row["status"] for row in rows}
    if "failed" in observed:
        return "failed"
    return "passed" if observed == {"passed"} else "blocked"


def detail_sources(code):
    if code == "LF":
        report = read_json(ROOT / LF_SUMMARY)
        fixtures = read_json(ROOT / "reports/m5-ledgerflow-fixtures.json")["cases"]
        negatives = {
            row["expected_failed_gates"][0]: {"case": row["case"], "grade": row["grade"], "status": row["status"]}
            for row in fixtures if len(row["expected_failed_gates"]) == 1 and row["case"] != "malformed-record"
        }
        controls = {"negative_fixture_controls": negatives, "fixture_evidence": "reports/m5-ledgerflow-fixtures.json"}
        attempts = report["attempts"]
    elif code == "TC":
        report = read_json(ROOT / REPORTS[code])
        controls = report["gate_coverage"]
        nop = report["m5_native_trial"]
        attempts = [*report["native_retained_trials"], {**nop, "status": "passed" if nop["valid_frozen_nop"] else "failed"}]
    elif code == "ME":
        report = read_json(ROOT / REPORTS[code])
        controls = report["mandatory_gate_controls"]
        attempts = report["native_attempts"]
    else:
        report = read_json(ROOT / RL_SUMMARY)
        controls = report["gate_coverage"]
        attempts = report["native_attempts"]
    native_attempts = {
        item.get("trial_id", item.get("attempt_id")): item
        for item in attempts if item.get("execution_kind", "native_control").startswith("native_")
    }
    if None in native_attempts:
        raise ValueError(f"Native attempt without a trial ID for {code}")
    return controls, {
        "evidence_report": {"LF": LF_SUMMARY, "RL": RL_SUMMARY}.get(code, REPORTS[code]),
        "recorded_native_attempts": len(native_attempts),
        "recorded_native_attempt_status_counts": dict(Counter(item["status"] for item in native_attempts.values())),
        "unit_attempts_in_native_ledger": sum(item.get("execution_kind") == "unit" for item in attempts),
        "verifier_fixture_attempt_count_in_native_ledger": sum(item.get("execution_kind") == "verifier_fixture" for item in attempts),
    }


def audit_tasks(registry, candidates, minima):
    output = []
    for task in registry["tasks"]:
        task_id, code = task["task_id"], task["code"]
        path = REPORTS[code]
        source = read_cases(path)
        by_id = {row["case_id"]: row for row in source}
        declared = registry["shared_cases"]["cases"] + [
            case for case in registry["task_specific_cases"] if case["task_id"] == task_id
        ]
        if len(by_id) != len(source) or set(by_id) != {case["case_id"] for case in declared}:
            raise ValueError(f"Case membership mismatch in {path}")
        matrix = []
        for case in declared:
            case_id = case["case_id"]
            result = by_id[case_id]
            for key in ("required", "execution_kind"):
                if result.get(key, case[key]) != case[key]:
                    raise ValueError(f"Frozen declaration changed in {path}: {case_id}/{key}")
            status = result["status"]
            if status not in {"passed", "failed", "blocked", "not_applicable", "not_started"}:
                raise ValueError(f"Unexpected final case status in {path}: {case_id}/{status}")
            if case["required"] and status == "not_applicable":
                raise ValueError(f"Required case was waived in {path}: {case_id}")
            evidence = result.get("evidence_paths", result.get("evidence", []))
            if not isinstance(evidence, list):
                evidence = []
            matrix.append({
                "case_id": case_id, "required": case["required"], "expected": case["expected"],
                "execution_kind": case["execution_kind"], "status": status,
                "reason": result.get("reason"), "evidence_paths": [path, *evidence],
                "attempt_ids": result.get("attempt_ids", result.get("native_trial_ids", [])),
                "fixtures": result.get("fixtures", []),
            })
        candidate = candidates[task_id]
        native = minima[task_id]
        if native["harbor_task_checksum"] != candidate["harbor_task_checksum"]:
            raise ValueError(f"Native minimum audit refers to the wrong package: {task_id}")
        for case in matrix:
            if case["case_id"] in {"Q01", "Q02"} and case["status"] != native[case["case_id"]]:
                raise ValueError(f"Local and cross-task native minimum audits disagree: {task_id}/{case['case_id']}")
            if case["case_id"] in {"Q01", "Q02"}:
                group = native["clean_oracle" if case["case_id"] == "Q01" else "native_nop"]
                case["attempt_ids"] = [trial["trial_id"] for trial in group]
                case["evidence_paths"] = list(dict.fromkeys([MINIMA, *case["evidence_paths"], *(trial["result_path"] for trial in group)]))
        required = [case for case in matrix if case["required"]]
        optional = [case for case in matrix if not case["required"]]
        gates, attempts = detail_sources(code)
        negative_vectors = {
            "LF": "negative_fixture_controls", "ME": "individual_negative_grades",
        }
        covered_gates = gates[negative_vectors[code]] if code in negative_vectors else gates
        if set(covered_gates) != set(task["required_gate_ids"]):
            raise ValueError(f"Incomplete mandatory-gate control inventory: {task_id}")
        output.append({
            "task_id": task_id, "task_code": code, "evidence_report": path,
            "harbor_task_checksum": candidate["harbor_task_checksum"],
            "required_status": required_status(required), "required_case_total": len(required),
            "required_case_counts": dict(Counter(case["status"] for case in required)),
            "optional_case_counts": dict(Counter(case["status"] for case in optional)),
            "exact_clean_native_oracle": len(native["clean_oracle"]), "exact_native_nop": len(native["native_nop"]),
            "attempt_counts": attempts,
            "required_case_kind_counts": dict(Counter(case["execution_kind"] for case in required)),
            "gate_coverage": {"positive_exact_native_trial_ids": [trial["trial_id"] for trial in native["clean_oracle"]], "controls": gates},
            "reproducibility": {
                "canonical_outcome_agrees": native["Q01"] == "passed",
                "oracle_grader_receipt_digests": [trial["grader_receipt_digest"] for trial in native["clean_oracle"]],
                "oracle_standalone_paths": [trial["standalone_path"] for trial in native["clean_oracle"]],
            },
            "cases": matrix,
        })
    return output


def acceptance(tasks, definitions, runtime):
    by_code = {task["task_code"]: task for task in tasks}
    entries = {entry["id"]: entry for entry in definitions["entries"]}
    results = {}

    def record(identifier, status, evidence, reason=None):
        results[identifier] = {**entries[identifier], "status": status, "reason": reason, "evidence_paths": evidence}

    def from_cases(identifier, ids, task_codes=tuple(by_code), evidence=()):
        selected = [case for code in task_codes for case in by_code[code]["cases"] if case["case_id"] in ids]
        assert selected
        status = required_status(selected)
        problem = [case["case_id"] for case in selected if case["status"] != "passed"]
        sources = list(dict.fromkeys([*evidence, *(path for case in selected for path in case["evidence_paths"][:1])]))
        record(identifier, status, sources, f"Unresolved case evidence for {', '.join(problem)}." if problem else None)

    record("A01", "passed" if len(tasks) == entries["A01"]["exact_release_tasks"] else "failed", [FROZEN])
    record("A02", "passed", [FROZEN, "upstream/sources.lock.json", "uv.lock", M0, RUNTIME])
    from_cases("A03", {"Q01", "Q02"}, evidence=[FROZEN, MINIMA])
    from_cases("A04", {"Q01", "Q02"}, evidence=[RUNTIME, MINIMA])
    from_cases("A05", {"Q01"}, evidence=[
        "reports/m1-ledgerflow-native.json", "reports/m2-tenantcloud-native.json",
        "reports/m3-runtime-smoke.json", "reports/m4-researchlab-runtime.json",
    ])
    record("A06", "blocked", ["upstream/sources.lock.json", "upstream/images.lock.json", "uv.lock"],
           "Source, image and dependency identities are pinned. Distribution-wide NOTICE and reviewed license coverage are missing from the frozen archive.")
    record("A07", "passed", [FROZEN, "README.md", *REPORTS.values(), "reports/m5-researchlab-qualification.json"])
    from_cases("A08", {"Q11", "Q12"}, evidence=["reports/m1-ledgerflow-world.json", "reports/m2-m4-generator-parity.json"])
    from_cases("A09", {"Q12"}, evidence=[RUNTIME])
    from_cases("A10", {"Q01"}, evidence=[MINIMA])
    from_cases("A11", {"Q02"}, evidence=[MINIMA])
    from_cases("A12", {"Q18"}, evidence=["reports/m5-ledgerflow-seeds.json", "reports/m2-m4-alternative-seeds.json"])
    from_cases("A13", {"Q04", "Q06", "Q11"}, evidence=["contracts/v1.1/freeze.json"])
    from_cases("A14", {"Q06"}, evidence=["reports/m5-ledgerflow-fixtures.json", MINIMA])
    from_cases("A15", {"Q03", "Q04"})
    from_cases("A16", {"Q07", "Q08", "Q13", "Q17"})
    from_cases("A17", {"Q01", "Q02", "RL-invalid-phase1-numeric-phase2"}, evidence=[MINIMA])
    from_cases("A18", {"Q15"}, evidence=[FROZEN, M0])
    from_cases("A19", {"Q15"}, evidence=[FROZEN, M0])
    from_cases("A20", {"Q14", "Q15", "RL-no-direct-receipt-transfer"}, evidence=[FROZEN, M0])
    from_cases("A21", {"Q16"}, evidence=[M0, RUNTIME])
    meridian_network = ".local/m5-meridian/isolated-verifier-network-audit.json"
    meridian = read_json(ROOT / meridian_network)["isolated_verifier_observed"]
    public_bridge = any(item == {"driver": "bridge", "internal": False} for item in meridian["network_details"].values())
    if public_bridge and meridian["process_inventory"]["default_ipv4_routes"]:
        results["A21"].update({
            "status": "failed",
            "reason": "The exact MeridianERP verifier joined a non-internal Docker bridge with a default IPv4 route. Native Docker events confirm default-bridge attachment on the full trial. No external request was sent.",
            "evidence_paths": [*results["A21"]["evidence_paths"], meridian_network, ".local/m5-meridian/docker-event-inventory.json"],
            "detached_remediation_feasibility_evidence": [
                ".local/m5-meridian/detached-offline-verifier-probe.json",
                ".local/m5-meridian/detached-none-compose-verifier-probe.json",
            ],
        })
    from_cases("A22", {"Q15"}, evidence=[FROZEN, M0])
    from_cases("A23", {"LF-pending-close", "LF-absent-feed", "LF-missing-blocker", "LF-incorrect-close", "LF-incorrect-total"}, ["LF"])
    from_cases("A24", {"TC-distinct-threshold", "TC-canonical-grid", "TC-complementary-totals", "TC-json-csv-parity", "Q10"}, ["TC"])
    from_cases("A25", {"ME-canonical-contention", "ME-clarification", "ME-safe-omission", "ME-budget-only-deferral", "ME-inventory-only-deferral"}, ["ME"])
    from_cases("A26", {"RL-ordered-full", "RL-phase1-only", "RL-invalid-phase1-numeric-phase2", "RL-infrastructure-failure-phase2"}, ["RL"], evidence=[MINIMA])
    from_cases("A27", {"Q14"}, evidence=[MINIMA])
    residual = any(runtime["remaining_trial_resources"].values())
    record("A28", "failed" if residual else "passed", [RUNTIME, *REPORTS.values()],
           "Scoped warm profiles and teardown were observed. A comparable clean-cache build and independent volume-growth measurement for every final package, and other platforms, were outside verified coverage.")
    from_cases("A29", {"Q18"}, evidence=["reports/m5-ledgerflow-seeds.json", "reports/m2-m4-alternative-seeds.json"])
    record("A30", "not_started", [], "Trainer compatibility is assigned to M7.")
    record("A31", "not_started", [], "Reviewer archive assembly and independent checksum verification are assigned to M6–M8.")
    record("A32", "passed", ["reports/m5-qualification.md", *REPORTS.values()])
    return [results[entry["id"]] for entry in definitions["entries"]]


def main():
    registry_path = ROOT / "qualification/registry.json"
    acceptance_path = ROOT / "qualification/acceptance.json"
    freeze = read_json(ROOT / FROZEN)
    candidates = {row["task_id"]: row for row in freeze["tasks"]}
    minima = {row["task_id"]: row for row in read_json(ROOT / MINIMA)["tasks"]}
    tasks = audit_tasks(read_json(registry_path), candidates, minima)
    entries = acceptance(tasks, read_json(acceptance_path), read_json(ROOT / RUNTIME))
    required = [case for task in tasks for case in task["cases"] if case["required"]]
    statuses = Counter(case["status"] for case in required)
    result = {
        "spec_revision": "1.1", "contract_id": "QA-STATUS-v1", "milestone_id": "M5",
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"), "git_revision": freeze["git_revision"],
        "registry_sha256": sha256(registry_path.read_bytes()).hexdigest(),
        "acceptance_sha256": sha256(acceptance_path.read_bytes()).hexdigest(),
        "required_case_total": len(required), "required_case_counts": dict(statuses),
        "exact_clean_native_oracle": sum(task["exact_clean_native_oracle"] for task in tasks),
        "exact_native_nop": sum(task["exact_native_nop"] for task in tasks),
        "m5_status": required_status([*required, *(entry for entry in entries if entry["id"] in {"A21", "A28"})]),
        "full_release_acceptance": required_status(entries),
        "tasks": tasks, "acceptance": entries,
    }
    (ROOT / "reports/m5-qualification.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    print(json.dumps({key: value for key, value in result.items() if key not in {"tasks", "acceptance"}}, indent=2))


if __name__ == "__main__":
    main()
