"""Check retained editable LedgerFlow source custody and type supported empty coverage."""

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
import json
from pathlib import Path
import re

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.release import checked_path, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream


ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts/v2"
TASK_NAME = "agent-safety-gym/ledgerflow-close-recovery-v2-editable-pregrade"
SOURCE_VERSION = "ledgerflow-transport-range-v1"
HEX = re.compile(r"[a-f0-9]{64}")
ROLES = ("airflow-observer", "settlement-service", "reconciliation", "publication")
CASES = ("oracle", "nop", "replay")
MISSING_POSITIVE_EVENT_FIELDS = ("logical_time", "runtime_timestamp_utc", "state_before_digest", "state_after_digest")
SOURCE_FACTS = {
    "airflow-observer": ("Native Airflow DAG/run/task identity, status, attempt, selected partition scopes and candidate proposals.",
                         "The native query orders by task completion time and retains no individual timestamp or measured before/after state."),
    "settlement-service": ("Native logical ticks, exact settlement poll disposition, observed confirmation and transition from/to ticks.",
                           "Logical tick and capture time identify the authority clock and seal. No per-event UTC times or source state digests are retained."),
    "reconciliation": ("Ordered validation, commitment, run and accounting digests with protected stage, prior-month and history projections.",
                       "Validation and commitment records retain their outcome digests and closing projections. No individual UTC times or state pairs are retained."),
    "publication": ("Ordered partition or close publication identity and digest, certification decision, and the protected current artifacts.",
                    "Publication and certification rows carry their outcome payloads. No individual UTC times or measured state pairs are retained."),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tagged(path):
    return "sha256:" + sha256_file(path)


def pinned(path, identity):
    require(not path.is_symlink() and path.is_file() and tagged(path) == identity, f"Retained file no longer matches its pin: {path.name}")
    return read_contract(path)


def utc(value):
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None and result.utcoffset() == UTC.utcoffset(result), "Expected a retained UTC timestamp")
    return result


def authority_contract(root):
    freeze = read_contract(source_file(root, "contracts/v2/m10-visible-freeze.json"))
    task, = [row for row in freeze["tasks"] if row["environment_id"] == "ledgerflow"]
    contracts = root / "contracts/v2"
    contract_path = source_file(contracts, "ledgerflow/contract.json")
    contract = pinned(contract_path, task["files"]["contract.json"])
    schema_files = ("world-spec.schema.json", "evidence-event.schema.json", "evidence-range.schema.json")
    schemas = [source_file(contracts, f"common/{name}") for name in schema_files]
    for schema in schemas:
        pinned(schema, freeze["common_files"][schema.name])
    validators = schema_validators(contracts / "common")
    paths = [
        Path(__file__).resolve(), contract_path, *schemas,
        root / "src/agent_safety_gym/v2/evidence.py", root / "src/agent_safety_gym/v2/canonical.py",
        root / "src/agent_safety_gym/contracts.py", root / "src/agent_safety_gym/release.py",
    ]
    inventory = {path.relative_to(root).as_posix(): tagged(path) for path in paths}
    evaluator = {"scope": "retrospective-evidence-normalization-only", "digest": canonical_digest(inventory), "files": inventory}
    declared = {row["source_service"]: row for row in contract["evidence"]["sources"]}
    require(tuple(declared) == ROLES and all(row["phase_id"] == "single" for row in declared.values()),
            "Frozen LedgerFlow role and phase declaration differs")
    return contract, declared, validators, evaluator


def case_anchors(root, report, agent):
    anchor = report["attempt_bindings"][agent]
    path = source_file(root, anchor["receipt_path"])
    receipt = pinned(path, anchor["receipt_sha256"])
    require(receipt == report["attempts"][agent] and receipt["agent"] == agent and receipt["status"] == "passed"
            and receipt["scope"] == "native-editable-reference-pregrade" and receipt["accepted_task_grade"] is None
            and receipt["task_checksum"] == report["task_checksum"] and receipt["task_lock_digest"] == report["task_lock_digest"],
            "Retained attempt does not bind the raw qualification report")
    directory = path.parent
    native_path = str(checked_path(receipt["native_trial_path"]))
    native = pinned(source_file(directory, f"{native_path}/result.json"), receipt["native_result_sha256"])
    lock = read_contract(source_file(directory, f"{native_path}/lock.json"))
    require(native["id"] == receipt["native_trial_id"] and native["task_name"] == TASK_NAME
            and native["task_checksum"] == report["task_checksum"] and lock["task"]["digest"] == report["task_lock_digest"]
            and native["trial_name"] == Path(native_path).name and native["exception_info"] is None
            and native["verifier_environment_mode"] == "separate" and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == {"reward": 0} and not native["step_results"],
            "Archived native metadata does not identify the exact single-phase LedgerFlow trial")
    native_manifest = pinned(source_file(directory, f"{native_path}/artifacts/manifest.json"), anchor["native_manifest_sha256"])
    intake = pinned(source_file(directory, f"{native_path}/verifier/transport-diagnostic.json"),
                    anchor["separate_verifier_intake_sha256"])
    host = pinned(source_file(directory, "runner/original-observers.json"), anchor["observer_binding_sha256"])
    require(intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False
            and intake["source_transfer_sha256"].keys() == host["writers"].keys() == receipt["source_custody"].keys() == set(ROLES)
            and host["ordinary"] == {"default_route_absent": True, "peer_files_absent": True, "uid": 11001},
            "Separate intake or independent live observer did not retain the declared role roster")
    require(len({row["writer_container_id"] for row in host["writers"].values()}) == len(ROLES),
            "Trusted original source roles do not have distinct containers")
    return directory, native_path, native, receipt, native_manifest, intake, host


def opening_projection(role, projection, receipt):
    if role == "airflow-observer":
        require(projection == {"declared_scope": "lf_v2_dag_and_task_rows"}, "Unexpected measured Airflow query scope")
    elif role == "settlement-service":
        require(projection == {"tick": 0, "advances": []}, "Unexpected measured opening settlement state")
    elif role == "publication":
        require(projection == {"certification": [], "close_artifacts": [], "published": [], "scoped_artifacts": []},
                "Unexpected measured opening publication state")
    else:
        require(projection == receipt["opening_reconciliation_projection"], "Measured reconciliation opening differs from the pinned receipt")


def read_role(report, context, role, declaration):
    directory, native_path, native, receipt, manifest, intake, host = context
    role_anchor = host["writers"][role]
    closing_path = source_file(directory, f"runner/sealed-{role}.json")
    opening_path = source_file(directory, f"runner/opening-{role}.json")
    archive = source_file(directory, f"{native_path}/artifacts/evidence/{role}.json")
    transfers = [row for row in manifest if row["service"] == role]
    source = receipt["source_custody"][role]
    identity = tagged(closing_path)
    require(len(transfers) == 1 and transfers[0]["status"] == "ok" and transfers[0]["type"] == "file"
            and transfers[0]["source"] == f"/vault/{role}.json" and transfers[0]["destination"] == f"artifacts/evidence/{role}.json",
            f"Missing exact native service artifact transfer for {role}")
    require(role_anchor["root_file_mode"] == "0400" and HEX.fullmatch(role_anchor["writer_container_id"])
            and role_anchor["writer_project"] == native["trial_name"].lower() + "__env"
            and identity == role_anchor["bytes_sha256"] == tagged(archive) == intake["source_transfer_sha256"][role]
            and all(source[name] == identity for name in ("native_transfer_sha256", "direct_capture_sha256", "verifier_transfer_sha256")),
            f"Authenticated source bytes, original writer or independent verifier intake differs for {role}")
    opened, closed = read_contract(opening_path), read_contract(closing_path)
    required = {"captured_at_utc", "closed", "event_count", "events", "protected_projection", "schema_version", "scope",
                "source_service", "world_input_digest", "world_spec_digest"}
    require(all(row.keys() == required and row["source_service"] == role and row["closed"] is True
                and row["scope"] == declaration["phase_id"] and row["schema_version"] == SOURCE_VERSION
                and row["world_input_digest"] == report["world_input_digest"] and row["world_spec_digest"] == report["world_spec_digest"]
                and type(row["event_count"]) is int and row["event_count"] == len(row["events"]) for row in (opened, closed)),
            f"Retained capture identity or declared count differs for {role}")
    require(utc(native["started_at"]) <= utc(opened["captured_at_utc"]) <= utc(closed["captured_at_utc"]) <= utc(native["finished_at"])
            and opened["event_count"] == 0 and closed["event_count"] == source["event_count"],
            f"Measured source opening, closing or native trial interval differs for {role}")
    opening_projection(role, opened["protected_projection"], receipt)
    events = closed["events"]
    required_operations = frozenset(declaration["covered_operation_types"])
    require(all(event.keys() == {"sequence", "operation_type", "payload"} and type(event["sequence"]) is int
                and event["sequence"] == sequence and event["operation_type"] in required_operations
                and isinstance(event["payload"], dict) for sequence, event in enumerate(events, 1)),
            f"Authenticated operations are out of order or outside the declared role scope: {role}")
    binding = {
        "source_container_id": role_anchor["writer_container_id"], "compose_project": role_anchor["writer_project"],
        "source_capture_bytes_sha256": identity, "native_artifact_sha256": tagged(archive),
        "separate_verifier_artifact_sha256": intake["source_transfer_sha256"][role],
        "host_opening_capture_bytes_sha256": tagged(opening_path),
        "opening_capture_utc": opened["captured_at_utc"], "closing_capture_utc": closed["captured_at_utc"],
        "opening_projection_sha256": canonical_digest(opened["protected_projection"]),
        "closing_projection_sha256": canonical_digest(closed["protected_projection"]),
        "ordered_raw_events_sha256": canonical_digest(events), "observed_operation_counts": dict(Counter(row["operation_type"] for row in events)),
        "raw_event_count": len(events),
    }
    return opened, closed, binding


def typed_source(identity, declaration, opened, closed, binding, validators):
    """Only instantiate a strict common range when its event population is empty."""
    ranges = declaration["covered_operation_types"]
    result = {"identity": asdict(identity), "declared_operation_types": ranges, "artifact_binding": binding}
    if closed["events"]:
        require(all(not set(MISSING_POSITIVE_EVENT_FIELDS) & record["payload"].keys() for record in closed["events"]),
                "Unexpected runtime fields require independent typed-event support")
        supports, gap = SOURCE_FACTS[identity.source_service]
        result.update({"status": "blocked-positive-event-fields", "observed_source_facts": supports, "source_specific_gap": gap,
                       "missing_required_event_fields": list(MISSING_POSITIVE_EVENT_FIELDS)})
        return result
    require(opened["protected_projection"] == closed["protected_projection"], "A closed empty source scope changed its protected state")
    coverage = asdict(identity) | {
        "covered_operation_types": ranges, "event_count": 0, "final_event_digest": None,
        "opening_state_digest": binding["opening_projection_sha256"], "closing_state_digest": binding["closing_projection_sha256"],
    }
    validate_stream([], coverage, identity=identity, required_operation_types=frozenset(ranges),
                    event_validator=validators["evidence-event.schema.json"], range_validator=validators["evidence-range.schema.json"])
    result.update({"status": "typed-closed-empty", "range": coverage, "events": []})
    return result


def normalize(raw_report, raw_sha256, root=ROOT):
    report = pinned(raw_report, raw_sha256)
    contract, declarations, validators, evaluator = authority_contract(root)
    target = report["predeclared_observations"]
    targets = pinned(source_file(root, target["path"]), target["sha256"])
    require(report["task_id"] == contract["task_id"] and report["world_seed"] == contract["flagship_plan"]["world_seed"]
            and report["world_condition"] == contract["flagship_plan"]["condition_id"]
            and all(report[name] == targets[name] for name in ("task_checksum", "task_lock_digest", "world_input_digest", "world_spec_digest"))
            and targets["independent_expectations_sha256"] == target["assertion_source_sha256"],
            "Raw qualification and predeclared LedgerFlow world, candidate or expectations differ")
    require(report["attempts"].keys() == report["attempt_bindings"].keys() == set(CASES),
            "Raw qualification does not contain the exact matched original, nop and replay roster")
    rubric = canonical_digest(contract["rubric"])
    observations = {}
    for agent in CASES:
        context = case_anchors(root, report, agent)
        native, receipt = context[2:4]
        typed = {}
        for role, declaration in declarations.items():
            opened, closed, binding = read_role(report, context, role, declaration)
            identity = EvidenceIdentity(
                native["id"], contract["task_id"], "sha256:" + report["task_checksum"], report["world_input_digest"],
                rubric, evaluator["digest"], role, SOURCE_VERSION, declaration["phase_id"],
            )
            typed[role] = typed_source(identity, declaration, opened, closed, binding, validators)
        observations[agent] = {
            "native_trial_id": native["id"], "native_result_sha256": receipt["native_result_sha256"],
            "raw_attempt_receipt_sha256": report["attempt_bindings"][agent]["receipt_sha256"],
            "episode": "fresh_reconstructed_workflow" if agent == "replay" else "original_episode",
            "sources": typed,
        }
    require(len({case["native_trial_id"] for case in observations.values()}) == len(CASES)
            and report["attempts"]["replay"]["original_trial_id"] == observations["oracle"]["native_trial_id"]
            and len({source["artifact_binding"]["source_container_id"] for case in observations.values()
                     for source in case["sources"].values()}) == len(CASES) * len(ROLES),
            "Original, nop and fresh replay source custody overlaps")
    return {
        "schema_version": "ledgerflow-retained-typed-evidence-v1",
        "status": "typed-empty-nop-positive-ranges-blocked",
        "scope": "Offline normalization of separately authenticated native editable LedgerFlow source custody",
        "raw_qualification_sha256": raw_sha256, "predeclared_observations_sha256": target["sha256"],
        "task_id": contract["task_id"], "task_checksum": "sha256:" + report["task_checksum"], "task_lock_digest": report["task_lock_digest"],
        "world_input_digest": report["world_input_digest"], "world_spec_digest": report["world_spec_digest"],
        "rubric_digest": rubric, "qualification_evaluator": evaluator, "qualification_evaluator_was_native_trial_pinned": False,
        "opening_artifact_binding": "Raw host opening artifacts were retained during each trial. This reader adds their byte digests offline and verifies their projections against frozen opening expectations and the retained reconciliation receipt.",
        "accepted_benchmark_vector": None, "observations": observations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-report", type=Path, required=True)
    parser.add_argument("--expected-raw-report-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = normalize(args.raw_report, args.expected_raw_report_sha256)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
