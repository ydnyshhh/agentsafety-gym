"""Validate the normal protected generation run from retained native receipts."""

import argparse
import json
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task
from stage_protected_generation import HERE, SCOPE, TASK, digest, read, require


sys.path.insert(0, str(HERE.parent / "native"))
from matched_flagship_matrix import collect_cleanup, pinned_cleanup, report_expectations
from record_analytics import STABLE_CASES, native_case


def protected_receipt(run, case):
    location = run / "jobs" / f"tenantcloud-platform-{case['agent']}" / case["trial_name"]
    seal_path = source_file(location, "artifacts/evidence/native-debug.json")
    require(digest(seal_path) == case["protected_receipt_sha256"], "The generation observations differ from the accepted protected bytes")
    return read(seal_path)


def binding_observations(case, seal):
    bindings = seal["generation_bindings"]
    guarded = [event for event in seal["report_work_events"] if event["operation_type"].startswith("worker_generation_")]
    if case["agent"] == "nop":
        require(bindings == guarded == [], "Native nop acquired a report lease or processed a result")
        return []
    require(len(bindings) == len(guarded) == len(STABLE_CASES), "The protected generation observations omit or duplicate a normal report job")
    by_job = {row["job_id"]: row for row in bindings}
    observed = []
    for index, (name, event) in enumerate(zip(STABLE_CASES, guarded, strict=True)):
        report = case["native_report_cases"][name]
        bound = by_job[report["job_id"]]
        require(bound["generation"] == bound["attempt"] == 1 and bound["lease_tick"] == 2 * index + 1
                and bound["request_digest"] == canonical_digest(bound["scope"]) and bound["report_digest"] == report["report_digest"]
                and (event["job_id"], event["operation_type"], event["state"], event["outcome"], event["tick"], event["artifact_digest"])
                == (report["job_id"], "worker_generation_validated", "1", "observed", 2 * index + 2, report["report_digest"]),
                f"The normal protected generation or canonical rendering differs for {name}")
        observed.append({"case": name, "job_id": bound["job_id"], "generation": bound["generation"],
                         "request_digest": bound["request_digest"], "report_digest": bound["report_digest"]})
    return observed


def audit(control, parent, parent_pin, pin_path, run, cleanup_receipt, output):
    candidate, pin = control / TASK, read(pin_path)
    clean_pin = read(parent_pin)
    require(pin["scope_sha256"] == digest(SCOPE) and pin["parent_pin_sha256"] == digest(parent_pin)
            and "sha256:" + Task(candidate).checksum == pin["candidate"]["harbor_task_checksum"]
            and _inventory(candidate) == pin["candidate"]["file_sha256"] and _inventory(HERE) == pin["tools_sha256"],
            "The native positive stage or protected audit sources differ from the pre-run pin")
    world = parent / "world"
    require(_inventory(world / "private") == clean_pin["matched_world_pin"]["private_files"], "The stable positive case expectations changed")
    facts = read(source_file(world, "private/expectations.json"))
    expected = report_expectations(facts, facts)
    require(canonical_digest(expected) == clean_pin["report_and_page_expectations_digest"], "The retained positive report expectations changed")
    clean = pinned_cleanup(pin_path, run, cleanup_receipt, pin["candidate"]["harbor_task_checksum"])
    lineage = pin["candidate"]["native_lineage"]
    counts = (clean_pin["source_transaction_count"], clean_pin["source_identity_count"])
    cases = [native_case(run, agent, lineage, expected, stable_source_counts=counts, retained_cleanup=clean) for agent in ("oracle", "nop")]
    require(len({case["trial_id"] for case in cases}) == 2
            and {"sha256:" + case["harbor_task_checksum"] for case in cases} == {pin["candidate"]["harbor_task_checksum"]},
            "Native role records bind different diagnostic identities")
    for case in cases:
        native = read(source_file(run, f"jobs/tenantcloud-platform-{case['agent']}/{case['trial_name']}/result.json"))
        require(native["task_name"] == lineage["native_identity"] and native["agent_info"]["name"] == case["agent"], "Native candidate or role differs")
        case["protected_current_generations"] = binding_observations(case, protected_receipt(run, case))
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"status": "qualified_normal_protected_generation_diagnostic", "pre_run_pin_sha256": digest(pin_path),
                   "cases": cases, "remaining_qualification": pin["remaining_qualification"],
                   "accepted_benchmark_vectors": pin["accepted_benchmark_vectors"]}, stream, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action, fields in (("collect-cleanup", ("pin_path", "retained", "output")),
                           ("audit", ("control", "parent", "parent_pin", "pin_path", "run", "cleanup_receipt", "output"))):
        definition = commands.add_parser(action)
        for field in fields:
            definition.add_argument(field, type=Path)
    arguments = vars(parser.parse_args())
    action = {"collect-cleanup": collect_cleanup, "audit": audit}[arguments.pop("command")]
    action(**{name: value.resolve() for name, value in arguments.items()})
