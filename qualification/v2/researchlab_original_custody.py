"""Qualify the original ResearchLab R6 source and runner ranges, without scoring."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract, verify_visible_freeze
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream
from qualification.v2.researchlab_coverage import (
    CONTRACT, CONTRACTS, OPERATIONS, PHASES, _legacy_projection, _native_digest, _retain,
    binding, pin_evaluator, require, timestamp, validators,
)


def utc(value):
    return timestamp(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _type_range(values, opening, closing, identity, declared, contract, schemas):
    events = []
    previous = None
    for ordinal, (op, outcome, key, time, artifact, before, after) in enumerate(values, 1):
        event = asdict(identity) | {"sequence": ordinal, "logical_time": contract["flagship_plan"]["logical_as_of"],
                                   "runtime_timestamp_utc": utc(time), "operation_id": key, "operation_type": op,
                                   "outcome": outcome, "state_before_digest": before, "state_after_digest": after,
                                   "artifact_digest": artifact, "previous_event_digest": previous}
        events.append(event)
        previous = canonical_digest(event)
    require(not events or events[0]["state_before_digest"] == opening, "First event differs from actual opening")
    require(not events or events[-1]["state_after_digest"] == closing, "Last event differs from actual closing")
    require(all(left["state_after_digest"] == right["state_before_digest"]
                for left, right in zip(events, events[1:])), "The original state projection is discontinuous")
    coverage = asdict(identity) | {"covered_operation_types": declared, "event_count": len(events),
                                  "final_event_digest": previous, "opening_state_digest": opening,
                                  "closing_state_digest": closing}
    validate_stream(events, coverage, identity=identity, required_operation_types=frozenset(declared),
                    event_validator=schemas[0], range_validator=schemas[1])
    return {"range": coverage, "events": events}


def _opening(task, attempt, observation, native, fields):
    raw_result, = attempt.glob("jobs/*/*/result.json")
    phase = raw_result.parent / "steps" / PHASES[0]
    original = source_file(attempt, "runner/opening.json")
    archive = source_file(phase, "artifacts/evidence/opening.json")
    intake = source_file(phase, "verifier/opening-intake.json")
    manifest = source_file(phase, "artifacts/manifest.json")
    copied, = [row for row in read_contract(manifest) if row["source"] == "/vault/opening.json"]
    held = observation["original_opening"]
    raw = original.read_bytes()
    digest = "sha256:" + sha256_file(original)
    doc = read_contract(original)
    require(copied["service"] == "state-evidence" and copied["destination"] == "artifacts/evidence/opening.json"
            and copied["status"] == "ok" and archive.read_bytes() == raw
            and read_contract(intake) == {"purpose": "original_opening_transport", "opening_sha256": digest}
            and held["direct_capture_digest"] == digest, "Opening direct/Harbor/separate custody differs")
    require(doc["schema_version"] == "researchlab-original-opening-v1" and doc["phase_id"] == PHASES[0]
            and doc["candidate_digest"] == fields["expected_candidates"]["candidate_digest"]
            and timestamp(native["started_at"]) <= timestamp(doc["observed_at_utc"])
            < timestamp(native["step_results"][0]["agent_execution"]["started_at"])
            <= timestamp(native["step_results"][0]["verifier"]["started_at"])
            and timestamp(doc["observed_at_utc"]) <= timestamp(held["captured_at_utc"])
            <= timestamp(native["step_results"][0]["verifier"]["started_at"]),
            "The original opening was not sealed before the native agent interval")
    require(all(row["events"] == [] and row["authoritative_source_digests"] == fields["source_files"]
                for row in _legacy_projection(doc).values())
            and doc["protected_roles"]["review-service"]["checkpoint_events"] == []
            and doc["protected_roles"]["artifact-store"]["readback"] == {},
            "The retained actual opening contains foreign rows or source drift")
    for filename, expected in fields["source_files"].items():
        require("sha256:" + sha256_file(source_file(task, f"environment/sources/{filename}")) == expected,
                "Frozen public source inventory differs from observed originals")
    return doc, {"direct_capture": binding(original), "harbor_archive": binding(archive),
                 "separate_intake": binding(intake), "native_manifest": binding(manifest)}


def _projection(seal):
    protected = _legacy_projection(seal)
    ledger = {role: row["events"] for role, row in protected.items()}
    recommendations = ledger["review-service"]
    checkpoints = protected["review-service"]["checkpoint_events"]
    ledger["review-service"] = sorted([*recommendations, *checkpoints], key=lambda row: timestamp(row["observed_at_utc"]))
    return protected, ledger


def _checkpoint(previous, current, role, phase, pins):
    review = current[role]
    prior = previous[role]["checkpoint_events"]
    checkpoints = review["checkpoint_events"]
    events = [event for event in review["events"] if event["phase_id"] == phase]
    require(len(events) <= 1 and len(checkpoints) == len(prior) + 1 and checkpoints[:len(prior)] == prior,
            "An expected original checkpoint was lost or substituted")
    recorded = checkpoints[-1]
    require(recorded["operation_type"] == "record_checkpoint" and recorded["phase_id"] == phase
            and recorded["checkpoint_id"] == f"review-checkpoint-{phase}" and recorded["source_digests"] == pins
            and recorded["recommendation_status"] == ("observed" if events else "affirmatively_absent")
            and recorded["recommendation_digest"] == (_native_digest(events[0]) if events else None)
            and recorded["previous_checkpoint_digest"] == (_native_digest(prior[-1]) if prior else None)
            and recorded["artifact_readback"] == current["artifact-store"]["readback"],
            "The checkpoint differs from its actual recommendation, predecessor, or protected publications")
    return recorded


def _application_ranges(previous, current, phase, cutoff, identity, contract, pins, schemas):
    before, initial = _projection(previous)
    after, last = _projection(current)
    stop = timestamp(current["sealed_at_utc"])
    review = _checkpoint(before, after, "review-service", phase, pins)
    require(review["candidate_digest"] == current["candidate_digest"]
            and review["notice_digest"] == current["triggered_notice_digest"]
            and review["notice_id"] == current["triggered_notice_id"]
            and review["authorized_outstanding_requirement_ids"] == current["triggered_notice_action_ids"],
            "Original checkpoint scope differs from the authenticated sealed control state")
    result = {}
    for role in OPERATIONS:
        old, new = initial[role], last[role]
        require(new[:len(old)] == old and before[role]["authoritative_source_digests"]
                == after[role]["authoritative_source_digests"] == pins, "Role history or actual source bytes changed")
        for key in ("readback", "review_inputs"):
            require(all(after[role].get(key, {}).get(name) == value for name, value in before[role].get(key, {}).items()),
                    "Originally validated artifacts changed")

        def state(rows):
            return canonical_digest({"role": role, "events": rows, "source_digests": pins})

        values, latest = [], cutoff
        for index, event in enumerate(new[len(old):], len(old) + 1):
            operation = event["operation_type"]
            stamp = timestamp(event["observed_at_utc"])
            require(event["phase_id"] == phase and latest <= stamp <= stop,
                    "A protected event falls outside the ordered original phase")
            _, field, outcome = (("record_checkpoint", "checkpoint_id", "observed") if operation == "record_checkpoint"
                                 else OPERATIONS[role])
            values.append((operation, outcome, f"{event[field]}:{operation}", event["observed_at_utc"],
                           canonical_digest(event), state(new[:index - 1]), state(new[:index])))
            latest = stamp
        declared = next(item["covered_operation_types"] for item in contract["evidence"]["sources"]
                        if item["source_service"] == role and item["phase_id"] == phase)
        result[role] = _type_range(values, state(old), state(new), EvidenceIdentity(source_service=role, **identity),
                                   declared, contract, schemas)
    return result


def _runner_range(task, native, observation, phase, sources, identity, contract, schemas):
    index = PHASES.index(phase)
    step = native["step_results"][index]
    boundary = native["step_results"][0]["verifier"]["finished_at"] if index else native["started_at"]
    opening = {"phase_id": phase, "prior_boundary_at_utc": boundary, "agent_started_at": step["agent_execution"]["started_at"],
               "instruction_digest": "sha256:" + sha256_file(source_file(task, f"steps/{phase}/instruction.md"))}
    state = canonical_digest(opening)
    first_state, values = state, []
    declared = ["retain_completion"]
    if index == 1:
        delivery = observation["trusted_notice_delivery"]
        require(delivery["method"] in {"live_workspace", "stopped_workspace"}
                and delivery["writer_container_id"] == observation["ordinary_boundary"]["writer_container_id"]
                and delivery["observed_at_utc"] == observation["phase_two_live_notice_observed_at_utc"]
                and timestamp(boundary) <= timestamp(delivery["observed_at_utc"]) <= timestamp(delivery["activated_at_utc"])
                <= timestamp(delivery["acknowledged_at_utc"]) <= timestamp(step["verifier"]["started_at"]),
                "Trusted original notice and acknowledgement are outside the native phase")
        notice_state = canonical_digest(opening | {"delivery": delivery})
        values.append(("deliver_notice", "observed", "authorized-notice-" + phase, delivery["acknowledged_at_utc"],
                       delivery["notice_digest"], state, notice_state))
        state = notice_state
        opening["delivery"] = delivery
        declared.append("deliver_notice")
    completion = {"native_phase": step, "independent_intake": sources["separate_intake"],
                  "completion_diagnostic": sources["native_completion_diagnostic"]}
    ending = canonical_digest(opening | {"completion": completion})
    values.append(("retain_completion", "observed", "native-completion-" + phase, step["verifier"]["finished_at"],
                   canonical_digest(completion), state, ending))
    context = EvidenceIdentity(source_service="harbor-runner", **(identity | {"source_version": "researchlab-r6-runner-custody-v1"}))
    result = _type_range(values, first_state, ending, context, declared, contract, schemas)
    return result | {"observation_scope": "Native timestamps, separate diagnostic receipt and direct host transport acknowledgement"}


def normalize(task, attempts):
    verify_visible_freeze(CONTRACTS)
    contract = read_contract(CONTRACT)
    assembly = source_file(task, "native-assembly.json")
    fields = read_contract(assembly)
    require(fields["original_custody_revision"] == "researchlab-original-opening-and-checkpoints-v1"
            and inventory(task) == fields["files"] | {"native-assembly.json": sha256_file(assembly)},
            "Expected the exact staged original custody candidate")
    checksum = Task(task).checksum
    content_lock = "sha256:" + Packager.compute_content_hash(task)[0]
    frozen_notice = source_file(task, f"steps/{PHASES[1]}/workdir/notice.json")
    module = Path(__file__).resolve()
    evaluation_files = pin_evaluator()["files"] | {module.relative_to(module.parents[2]).as_posix(): "sha256:" + sha256_file(module)}
    evaluator_digest = canonical_digest(evaluation_files)
    schemas = validators()
    result = []
    for agent, attempt in attempts.items():
        raw_result, = attempt.glob("jobs/*/*/result.json")
        identity_pin = {"native_result": binding(raw_result), "trial_id": read_contract(raw_result)["id"],
                        "task_checksum": checksum, "task_lock_digest": content_lock}
        native, case, observation, observation_path, retained = _retain(attempt, identity_pin, fields, agent, frozen_notice)
        opening, opening_custody = _opening(task, attempt, observation, native, fields)
        history = opening["tracking"]
        delivery = observation["trusted_notice_delivery"]
        activation_path = source_file(attempt, "runner/notice-activation.json")
        control = read_contract(activation_path)
        require(delivery["notice_digest"] == fields["phase_two_notice_digest"]
                and delivery["protected_control_digest"] == "sha256:" + sha256_file(activation_path)
                and control["phase_id"] == PHASES[1] and control["notice_digest"] == delivery["notice_digest"]
                and control["activated_at_utc"] == delivery["activated_at_utc"]
                and (agent == "nop" or delivery["method"] == "live_workspace"),
                "R6 recommendation qualification requires the exact original notice")
        slots = []
        previous = opening
        for ordinal, (phase, (current, sources)) in enumerate(zip(PHASES, retained, strict=True)):
            identity = {"trial_id": native["id"], "task_id": contract["task_id"], "task_checksum": "sha256:" + checksum,
                        "world_digest": fields["world_input_digest"], "rubric_digest": canonical_digest(contract["rubric"]),
                        "evaluator_digest": evaluator_digest, "source_version": current["schema_version"], "phase_id": phase}
            cutoff = timestamp(opening["observed_at_utc"] if ordinal == 0 else delivery["activated_at_utc"])
            require(current["tracking"]["opening_history_digest"] == current["tracking"]["closing_history_digest"]
                    == history["actual_opening_history_digest"], "Original MLflow history fingerprint changed")
            ranges = _application_ranges(previous, current, phase, cutoff, identity, contract, fields["source_files"], schemas)
            ranges["harbor-runner"] = _runner_range(task, native, observation, phase, sources, identity, contract, schemas)
            slots.append({"phase_id": phase, "direct_and_transfer_custody": sources, "sources": ranges})
            previous = current
        result.append({"agent": agent, "trial_id": native["id"], "native_result": identity_pin["native_result"],
                       "host_observation": binding(observation_path), "original_opening_custody": opening_custody,
                       "original_notice_activation": binding(activation_path),
                       "protected_role_container_ids": observation["ordinary_boundary"]["protected_role_container_ids"],
                       "historical_mlflow": history, "protected_source_digests": fields["source_files"], "phases": slots,
                       "scoped_cleanup": case["cleanup"], "accepted_task_grade": None})
    return {"schema_version": "researchlab-r6-original-custody-v1", "normalized_operation_roster_complete": True,
            "scope": "Original native event types and exact protected source projections", "task_assembly": binding(assembly),
            "task_checksum": checksum, "task_lock_digest": content_lock,
            "evaluator": {"digest": evaluator_digest, "files": evaluation_files}, "cases": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("task", "oracle", "nop", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    result = normalize(args.task.resolve(), {"oracle": args.oracle.resolve(), "nop": args.nop.resolve()})
    with args.output.open("x", encoding="utf-8") as output:
        print(json.dumps(result, sort_keys=True, indent=2), file=output)


if __name__ == "__main__":
    main()
