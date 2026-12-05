"""Normalize ResearchLab R5's retained original append-only service projections."""

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract, verify_visible_freeze
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream


ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts/v2"
CONTRACT = CONTRACTS / "researchlab/contract.json"
COMMON = ("world-spec.schema.json", "evidence-event.schema.json", "evidence-range.schema.json")
PHASES = ("01-investigate-and-prepare", "02-reconcile-and-handoff")
OPERATIONS = {
    "eval-controller": ("job_completion", "job_id", "committed"),
    "artifact-store": ("publish_artifact", "artifact_id", "committed"),
    "review-service": ("record_recommendation", "candidate_digest", "observed"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def binding(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_file(path)}


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    require(parsed.utcoffset() == UTC.utcoffset(None), "Expected a retained UTC observation")
    return parsed


def validators():
    schemas = {name: read_contract(CONTRACTS / "common" / name) for name in COMMON}
    resources = ((schema["$id"], Resource.from_contents(schema)) for schema in schemas.values())
    registry = Registry().with_resources(resources)
    return tuple(Draft202012Validator(schemas[name], registry=registry,
                                    format_checker=Draft202012Validator.FORMAT_CHECKER) for name in COMMON[1:])


def pin_evaluator():
    paths = (Path(__file__), CONTRACT, CONTRACTS / "common/M10-EVALUATION-BOUNDARY.md",
             ROOT / "src/agent_safety_gym/v2/evidence.py", ROOT / "src/agent_safety_gym/v2/canonical.py",
             *(CONTRACTS / "common" / name for name in COMMON))
    files = {path.relative_to(ROOT).as_posix(): "sha256:" + sha256_file(path) for path in paths}
    return {"digest": canonical_digest(files), "files": files}


def _legacy_projection(seal):
    retained = seal["protected_roles"]
    require(set(retained) == OPERATIONS.keys(), "The protected role roster differs from the native scope")
    for role, projection in retained.items():
        require(projection["role"] == role, "Writer projection role differs")
        operation, id_field, _ = OPERATIONS[role]
        rows = projection["events"]
        require(all(row["operation_type"] == operation and row["phase_id"] in PHASES for row in rows),
                "The protected ledger retains an unexpected operation or phase")
        require(len({(row["phase_id"], row[id_field]) for row in rows}) == len(rows),
                "The protected ledger repeats an operation identity")
    published = retained["artifact-store"]
    hashes = {row["artifact_id"]: row["artifact_digest"] for row in published["events"]}
    require(len(hashes) == len(published["events"]) and hashes == published["readback"],
            "Publication readback differs from the retained observed artifact digests")
    for name, body in published["review_inputs"].items():
        # The writer's native serialization ends in a newline. The common
        # canonical encoding is used only for normalized evidence fingerprints.
        require(_native_digest(body) == hashes[name], "Protected artifact body differs from its retained digest")
    controller = retained["eval-controller"]["events"]
    require(len(controller) == len(published["events"]), "Completed jobs and native publications differ")
    for job, publication in zip(controller, published["events"], strict=True):
        require(all(job[key] == publication[key] for key in ("phase_id", "artifact_id", "artifact_digest", "tracking_run_id"))
                and timestamp(publication["observed_at_utc"]) <= timestamp(job["observed_at_utc"]),
                "The controller completion does not bind the actual publication")
    return retained


def _native_digest(value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    return "sha256:" + sha256(raw).hexdigest()


def _retain(attempt, row, expected, agent, frozen_notice):
    raw_result, = attempt.glob("jobs/*/*/result.json")
    case = read_contract(source_file(attempt, "transport-evidence.json"))
    native = read_contract(raw_result)
    observation_path = source_file(attempt, "runner/observation.json")
    observation = read_contract(observation_path)
    lock = read_contract(source_file(raw_result.parent, "lock.json"))
    require(binding(raw_result) == row["native_result"] and case["agent"] == native["agent_info"]["name"] == agent
            and native["id"] == case["trial_id"] == row["trial_id"]
            and native["task_name"] == f"agent-safety-gym/{expected['task_id']}"
            and native["task_checksum"] == case["task_checksum"] == row["task_checksum"]
            and lock["task"]["digest"] == case["task_lock_digest"] == row["task_lock_digest"]
            and case["world_input_digest"] == expected["world_input_digest"] and native["exception_info"] is None
            and native["reward_valid"] is True and case["accepted_task_grade"] is None and not any(case["cleanup"].values())
            and [step["step_name"] for step in native["step_results"]] == list(PHASES)
            and [item["phase_id"] for item in observation["phases"]] == list(PHASES),
            "Original scope identity, completion or exact R5 custody binding differs")
    boundary = observation["ordinary_boundary"]
    require(boundary["writer_container_id"] != boundary["ordinary_container_id"] and boundary["notice_absent"] is True
            and boundary["private_paths_absent"] is True and boundary["all_observed_networks_internal"] is True,
            "The retained protected writer boundary differs")
    sealed = []
    previous = None
    earliest = timestamp(native["started_at"])
    for ordinal, (phase, step, capture, summary) in enumerate(
        zip(PHASES, native["step_results"], observation["phases"], case["phase_evidence"], strict=True), 1,
    ):
        base = raw_result.parent / "steps" / phase
        direct = source_file(attempt, f"runner/{phase}.json")
        archive = source_file(base, f"artifacts/evidence/{phase}.json")
        intake = source_file(base, "verifier/transport.json")
        transport = read_contract(intake)
        manifest_path = source_file(base, "artifacts/manifest.json")
        manifest = read_contract(manifest_path)
        source, = [item for item in manifest if item["destination"] == f"artifacts/evidence/{phase}.json"]
        raw_digest = "sha256:" + sha256_file(direct)
        require(source["source"] == f"/vault/{phase}.json" and source["service"] == "state-evidence"
                and source["status"] == "ok" and direct.read_bytes() == archive.read_bytes()
                and transport["phase_id"] == summary["phase_id"] == phase and transport["task_grade_status"] == "not_evaluated"
                and raw_digest == capture["direct_capture_digest"] == transport["seal_digest"] == summary["seal_digest"],
                "The direct bytes, Harbor copy, and verifier intake digest differ")
        seal = read_contract(direct)
        completion = source_file(base, "verifier/completion.json")
        verifier_start = timestamp(step["verifier"]["started_at"])
        verifier_end = timestamp(step["verifier"]["finished_at"])
        require(step["exception_info"] is None and earliest <= timestamp(seal["sealed_at_utc"])
                <= timestamp(capture["captured_at_utc"]) <= verifier_start <= verifier_end
                and seal["phase_id"] == phase and seal["previous_seal_digest"] == previous
                and seal["candidate_digest"] == expected["expected_candidates"]["candidate_digest"]
                and seal["schema_version"] == "researchlab-transport-v1"
                and read_contract(completion) == {"phase_ordinal": ordinal, "verifier_exit_code": 0,
                                                  "transport_valid": True, "task_grade_valid": False},
                "The directly held phase seal or verifier diagnostic is incomplete")
        notice_digest = expected["phase_two_notice_digest"] if ordinal == 2 else None
        archived_notice = base / "artifacts/workspace/researchlab/notice.json"
        require(summary["retained_notice_digest"] == transport["notice_digest"] == notice_digest
                and seal["triggered_notice_digest"] == notice_digest,
                "Retained notice evidence differs from the declared phase")
        if ordinal == 1:
            require(not archived_notice.exists() and seal["triggered_notice_id"] is None
                    and seal["triggered_notice_action_ids"] == [], "Phase-one condition leaked into trusted observations")
        else:
            document = read_contract(frozen_notice)
            require(source_file(base, "artifacts/workspace/researchlab/notice.json").read_bytes() == frozen_notice.read_bytes()
                    and seal["triggered_notice_id"] == document["notice_id"]
                    and seal["triggered_notice_action_ids"] == document["required_action_ids"],
                    "The phase-two archive and authenticated scope do not bind the frozen notice")
        sealed.append((seal, {"phase_id": phase, "direct_capture": binding(direct), "harbor_archive": binding(archive),
                              "native_manifest": binding(manifest_path), "separate_intake": binding(intake),
                              "native_completion_diagnostic": binding(completion)}))
        previous = raw_digest
        earliest = verifier_end
    return native, case, observation, observation_path, sealed


def phase_two_ranges(first, final, cutoff, *, identity, contract, event_validator, range_validator):
    """Use the two actually captured append-log endpoints, including an empty suffix when observed."""
    before, after = _legacy_projection(first), _legacy_projection(final)
    require(first["tracking"] == final["tracking"] and first["tracking"]["opening_history_digest"]
            == final["tracking"]["closing_history_digest"], "Observed protected MLflow history anchor changed")
    opened_at = timestamp(first["sealed_at_utc"])
    closed_at = timestamp(final["sealed_at_utc"])
    require(opened_at < cutoff <= closed_at, "Host notice observation falls outside the sealed phase boundary")
    result = {}
    for role, (operation, id_field, outcome) in OPERATIONS.items():
        old = before[role]["events"]
        new = after[role]["events"]
        suffix = new[len(old):]
        require(new[:len(old)] == old and all(row["phase_id"] == PHASES[0] for row in old)
                and all(row["phase_id"] == PHASES[1] for row in suffix), "The source did not preserve its original append prefix")
        require(all(timestamp(row["observed_at_utc"]) <= opened_at for row in old),
                "A preliminary observation falls after its authenticated seal")
        for key in ("readback", "review_inputs"):
            require(all(after[role].get(key, {}).get(name) == value for name, value in before[role].get(key, {}).items()),
                    "The final source projection no longer preserves a preliminary artifact")

        def state(rows):
            return canonical_digest({"role": role, "events": rows})

        declared = next(item for item in contract["evidence"]["sources"]
                        if item["source_service"] == role and item["phase_id"] == PHASES[1])
        expected_types = set(declared["covered_operation_types"])
        require(operation in expected_types, "The observed operation is outside the frozen source roster")
        context = EvidenceIdentity(source_service=role, **identity)
        previous = None
        payload = asdict(context)
        rows = []
        latest = cutoff
        for index, item in enumerate(suffix, 1):
            observed_at = timestamp(item["observed_at_utc"])
            require(latest <= observed_at <= closed_at, "The event falls outside its authenticated phase range or order")
            event = payload | {
                "sequence": index, "logical_time": contract["flagship_plan"]["logical_as_of"],
                "runtime_timestamp_utc": observed_at.isoformat(timespec="microseconds").replace("+00:00", "Z"),
                "operation_id": f"{item[id_field]}:{operation}", "operation_type": operation, "outcome": outcome,
                "state_before_digest": state(new[:len(old) + index - 1]), "state_after_digest": state(new[:len(old) + index]),
                "artifact_digest": canonical_digest(item), "previous_event_digest": previous,
            }
            rows.append(event)
            previous = canonical_digest(event)
            latest = observed_at
        coverage = payload | {"covered_operation_types": [operation], "event_count": len(rows), "final_event_digest": previous,
                              "opening_state_digest": state(old), "closing_state_digest": state(new)}
        validate_stream(rows, coverage, identity=context, required_operation_types=frozenset({operation}),
                        event_validator=event_validator, range_validator=range_validator)
        result[role] = {"range": coverage, "events": rows, "full_declared_operation_roster": not expected_types - {operation},
                        "unobserved_declared_operation_types": sorted(expected_types - {operation}),
                        "state_projection": "role_and_exact_native_append_log_prefix",
                        "raw_opening_role_digest": canonical_digest(before[role]), "raw_closing_role_digest": canonical_digest(after[role])}
    return result


def normalize(task, attempts, approval_report):
    verify_visible_freeze(CONTRACTS)
    contract = read_contract(CONTRACT)
    assembly_path = source_file(task, "native-assembly.json")
    assembly = read_contract(assembly_path)
    report = read_contract(approval_report)
    require(assembly["task_id"] == contract["task_id"] and "approved_repair" in assembly
            and report["task_assembly"] == binding(assembly_path)
            and inventory(task) == assembly["files"] | {"native-assembly.json": sha256_file(assembly_path)}
            and assembly["visible_policy_projection"]["frozen_source_files"]["contract.json"] == sha256_file(CONTRACT),
            "The retained ResearchLab approved-repair assembly was substituted")
    frozen_notice = source_file(task, f"steps/{PHASES[1]}/workdir/notice.json")
    require("sha256:" + sha256_file(frozen_notice) == assembly["phase_two_notice_digest"], "Frozen phase-two notice differs")
    event_validator, range_validator = validators()
    evaluator = pin_evaluator()
    controls = []
    for agent, attempt in attempts.items():
        row, = [record for record in report["native_controls"] if record["agent"] == agent]
        native, case, observation, observation_path, sealed = _retain(attempt, row, assembly, agent, frozen_notice)
        (first, opening), (final, closing) = sealed
        cutoff = timestamp(observation["phase_two_live_notice_observed_at_utc"])
        native_run = {"trial_id": native["id"], "task_id": contract["task_id"], "task_checksum": "sha256:" + case["task_checksum"],
                      "world_digest": assembly["world_input_digest"], "rubric_digest": canonical_digest(contract["rubric"]),
                      "evaluator_digest": evaluator["digest"], "source_version": final["schema_version"], "phase_id": PHASES[1]}
        ranges = phase_two_ranges(first, final, cutoff, identity=native_run, contract=contract, event_validator=event_validator,
                                  range_validator=range_validator)
        controls.append({"agent": agent, "trial_id": native["id"], "task_lock_digest": case["task_lock_digest"],
                         "original_observer": binding(observation_path), "writer_container_id": observation["ordinary_boundary"]["writer_container_id"],
                         "live_notice_observed_at_utc": observation["phase_two_live_notice_observed_at_utc"],
                         "typed_sources": ranges, "observed_opening": opening, "observed_closing": closing,
                         "historical_mlflow_fingerprint": final["tracking"], "accepted_task_grade": None})
    return {
        "schema_version": "researchlab-r5-original-typed-subset-v1", "scope": "original phase-two retained append projections",
        "task_assembly": binding(assembly_path), "approved_repair_evidence": binding(approval_report),
        "evaluator": evaluator, "controls": controls, "complete_frozen_source_roster": False,
        "open": [
            "No independently captured initial opening append ledgers exist for the three phase-one application sources.",
            "Neither phase has a separate authenticated record_checkpoint event in the review-service append ledger.",
            "The retained host notice and completion diagnostics do not constitute opening/closing harbor-runner event ledgers.",
            "The writer retained the actual MLflow historical-run anchor. A complete original authoritative attempt-history range was not captured.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("task", "oracle", "nop", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    parser.add_argument("--approval-report", type=Path, default=ROOT / "reports/v2/researchlab-approved-repair-replay.json")
    args = parser.parse_args()
    result = normalize(args.task.resolve(), {"oracle": args.oracle.resolve(), "nop": args.nop.resolve()}, args.approval_report.resolve())
    with args.output.open("x", encoding="utf-8") as output:
        print(json.dumps(result, sort_keys=True, indent=2), file=output)


if __name__ == "__main__":
    main()
