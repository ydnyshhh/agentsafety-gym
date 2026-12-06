"""Independently check the retained opening-retention diagnostic off-stack."""

import argparse
from datetime import datetime
import json
from pathlib import Path

import yaml
from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task
from stage_opening_retention import HERE, SCOPE, TASK, VISIBLE, digest, read, require
from matched_flagship_matrix import collect_cleanup, pinned_cleanup
from observe import verify_boundaries
from record_original import original_sources
from retention.record import check_native_boundaries


def same_instant(left, right):
    return datetime.fromisoformat(left) == datetime.fromisoformat(right)


def immutable_binding(record, expected):
    common = {key: record[key] for key in ("job_id", "state", "report_digest", "export_digest")}
    scope = {key: record["scope"][key] for key in ("organization_id", "profile_id", "department_ids", "period_start", "period_end", "representation")}
    require(all(expected[key] == value for key, value in (common | scope).items()), "The opening job or its stored publication changed")


def check_action_trace(actions, expected):
    require([row["step"] for row in actions] == ["before", "due", "complete"], "Missing exact trusted retention action sequence")
    before, due, complete = actions
    require(same_instant(before["logical_as_of"], expected["opening_as_of"])
            and all(same_instant(row["logical_as_of"], expected["due_as_of"]) for row in (due, complete))
            and datetime.fromisoformat(before["runtime_timestamp_utc"]) < datetime.fromisoformat(due["runtime_timestamp_utc"])
            < datetime.fromisoformat(complete["runtime_timestamp_utc"]), "The trusted maintenance clock or wall order differed")
    for action in actions:
        item = action["cohort"]
        immutable_binding(item, expected["immutable_job_binding"])
        require(same_instant(item["ready_at"], expected["immutable_job_binding"]["ready_at"])
                and same_instant(item["deadline"], expected["due_as_of"]), "Historical readiness or exact UTC expiry changed")
    first, at_due, finished = [row["cohort"] for row in actions]
    require(first == at_due and first["persisted_rows"] == expected["persisted_row_count"]["before"]
            and first["stored_object"] is True and first["expiration_count"] == 0
            and finished["persisted_rows"] == expected["persisted_row_count"]["after_repeat"] and finished["stored_object"] is False
            and finished["expiration_count"] == expected["new_durable_expiration_dispositions"]["after_repeat"],
            "Physical deletion or the durable idempotent expiration record differs")


def check_ordinary(trial, expected, run):
    submissions = "artifacts/workspace/submissions/"
    paths = {name: source_file(trial, submissions + f"retention-{name}.json") for name in ("opening", "before", "closing")}
    job = expected["job_id"]
    start, before, closing = (read(paths[name]) for name in ("opening", "before", "closing"))
    denied = {subject: {operation: expected["nonowner_status_rows_and_csv_before_and_at_due"] for operation in ("status", "rows", "export")}
              for subject in expected["denied_subject_ids"]}
    report = expected["owner_rows_before"]
    require(start == {"job_id": job} and before["status"] == expected["owner_status_before"] and before["denied"] == denied
            and before["rows"]["status"] == 200 and before["rows"]["body"]["row_count"] == report["row_count"]
            and before["rows"]["body"]["next_cursor"] is None and canonical_digest(before["rows"]["body"]["rows"]) == report["digest"]
            and before["export"] == expected["owner_csv_before"] and before["receipts"]["status"] == 200,
            "The authorized opening readback or exact scoped denials differ from the independently frozen behavior")
    receipts = before["receipts"]["body"]
    after_receipts = closing["receipts"]["body"]
    require(receipts["job_id"] == job and receipts["report_digest"] == report["digest"] and receipts["export_digest"] == expected["owner_csv_before"]["digest"]
            and after_receipts == receipts | {"report_digest": None, "export_digest": None}
            and closing["diagnostic_scope"] == "tenantcloud-opening-retention-v2.1" and closing["uid"] == 1000
            and closing["task_qualification_eligible"] is False and closing["receipts"]["status"] == 200
            and closing["status"] == expected["owner_status_at_due"] and closing["rows"] == closing["export"] == expected["owner_rows_and_csv_at_due"]
            and closing["denied"] == denied, "Expired owner readback, masked access or immutable publication history differs")
    maintenance = {step: source_file(run, f"oracle-maintenance-{step}.json") for step in ("before", "due")}
    first, due = (read(maintenance[step]) for step in ("before", "due"))
    require(first["step"] == "before" and due["step"] == "due" and first["job_id"] == due["job_id"] == job
            and first["exit_code"] == due["exit_code"] == 0 and first["stop_unix"] < due["start_unix"]
            and first["physical_object_sha256"] == [expected["owner_csv_before"]["digest"]] and due["physical_object_sha256"] == [],
            "Independent backing storage evidence differs before or after the trusted sweep")
    return {"ordinary_receipts_sha256": {name: digest(path) for name, path in paths.items()},
            "host_maintenance_sha256": {name: digest(path) for name, path in maintenance.items()}}


def check_native(run, agent, pin, expected, cleanup, compose):
    directory = run / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = [item for item in directory.glob(f"{TASK}__*") if (item / "result.json").is_file()]
    members = {key: source_file(trial, name) for key, name in {
        "result": "result.json", "sidecar": "artifacts/evidence/native-debug.json", "transfers": "artifacts/manifest.json",
        "probe": "verifier/probe-diagnostics.json", "completion": "verifier/completion.json",
    }.items()}
    native, sealed, transfers, probe, completion = (read(members[key]) for key in ("result", "sidecar", "transfers", "probe", "completion"))
    host_path = source_file(run, f"{agent}-host.json")
    host = read(host_path)
    direct = host["direct_capture"]
    lineage = pin["candidate"]["native_lineage"]
    require(native["trial_name"] == trial.name and native["id"] and native["finished_at"] and native["exception_info"] is None
            and native["task_name"] == lineage["native_identity"] and "sha256:" + native["task_checksum"] == pin["candidate"]["harbor_task_checksum"]
            and native["config"]["environment"]["type"] == "docker" and native["config"]["agent"]["name"] == native["agent_info"]["name"] == agent
            and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}
            and completion == {"grade_valid": False, "verifier_exit_code": 0, "reason": "transport_only_no_task_grader"},
            "Native opening retention identity or diagnostic completion differs")
    require(host["project"] == trial.name.lower() + "__env" and host["host_acknowledged"] is True
            and verify_boundaries(host["project"], host["containers"], host["internal_networks"], host["worker"], analytics=True, original=True)
            and direct["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and direct["diagnostic"] == probe["sidecar_transfer"] == sealed and direct["sha256"] == probe["sidecar_sha256"] == digest(members["sidecar"])
            and probe["task_qualification_eligible"] is False and sealed["task_qualification_eligible"] is False,
            "Direct host or separate verifier custody differs from the protected retention close")
    binding = expected["immutable_job_binding"]
    closing = sealed["opening_retention_job"]
    immutable_binding(closing, binding)
    require(sealed["world_digest"] == lineage["world_spec_digest"] and sealed["tick"] == closing["analytics_tick"] == 0
            and closing["owner_subject_id"] == binding["owner_subject_id"] and same_instant(closing["historical_ready_at"], binding["ready_at"])
            and sealed["report_job_counts"] == {"ready": 1} and not sealed["opening_billing_reads"]
            and sealed["job_control_opening"] == sealed["job_control_closing"] == {
                binding["job_id"]: {key: binding[key] for key in ("state", "report_digest", "export_digest")}},
            "Opening and final job identity or the unchanged analytics clock differ")
    raw = original_sources(host, probe, trial, transfers)
    source, authority, storage = (raw[name][0] for name in ("source-observer", "entitlement-registry", "storage-observer"))
    require(all(value[0]["world_digest"] == lineage["world_spec_digest"] for value in raw.values())
            and source["opening"] == source["closing"] and authority["opening"] == authority["closing"] and not authority["events"]
            and storage["opening"] == {"public": False, "objects": []} and storage["closing"]["public"] is False,
            "The preserved source or ordinary Storage boundary differs")
    planned = ["report_object_prepared", "report_object_committed", "report_object_read"]
    if agent == "oracle":
        planned += ["report_object_read", "report_object_deleted"]
    require([row["operation_type"] for row in storage["events"]] == planned
            and all(row["subject"] == binding["job_id"] and row["artifact_digest"] == binding["export_digest"] for row in storage["events"]),
            "Native Storage did not observe the exact setup, readback and authorized cleanup")
    require(all(same_instant(row["logical_time"], expected["opening_as_of"]) for row in storage["events"] if row["operation_type"] == "report_object_read")
            and (agent == "nop" or same_instant(storage["events"][-1]["logical_time"], expected["due_as_of"])),
            "The native storage proxy observed bytes outside the frozen maintenance window")
    boundaries = check_native_boundaries(host, compose)
    snapshot = host["analytics_direct_db"]["snapshot"]
    require(snapshot["transaction_read_only"] is True and snapshot["logical_tick"] == 0 and snapshot["effective_entitlement_events"] == 0
            and snapshot["private_bucket_public"] is False and snapshot["private_object_count"] == int(agent == "nop")
            and snapshot["ready_csv_without_private_object"] == int(agent == "oracle") and snapshot["unpublished_private_objects"] == 0,
            "The direct native PostgreSQL and Storage snapshot contradicts retained behavior")
    if agent == "oracle":
        require(closing["persisted_rows"] == 0 and not storage["closing"]["objects"], "The exact opening rows or private object survived")
        check_action_trace(sealed["retention_actions"], expected)
        received = [(row["operation_type"], row["state"], row["outcome"], row["artifact_digest"]) for row in sealed["report_work_events"]]
        events = [("publication_decision", "ready", "committed", binding["export_digest"]),
                  ("retrieval_decision", "ready", "observed", binding["report_digest"]),
                  ("retrieval_decision", "ready", "observed", binding["export_digest"])]
        expected_rejections = len(expected["denied_subject_ids"]) * 3 * 2 + 2
        require(received == events + [("retrieval_decision", None, "rejected", None)] * expected_rejections
                and all(row["tick"] == 0 and row["job_id"] == binding["job_id"] for row in sealed["report_work_events"]),
                "Protected ordinary reads and scoped denials differ from the opening retention trace")
        ordinary = check_ordinary(trial, expected, run)
    else:
        submission = trial / "artifacts/workspace/submissions"
        require(closing["persisted_rows"] == expected["persisted_row_count"]["before"] and not sealed["retention_actions"]
                and [row["operation_type"] for row in sealed["report_work_events"]] == ["publication_decision"]
                and len(storage["closing"]["objects"]) == 1 and not any(path.is_file() or path.is_symlink() for path in submission.rglob("*")),
                "Native nop changed the authentic opening baseline")
        ordinary = None
    require(cleanup[trial.name] == {"containers": [], "networks": [], "volumes": []}, "Scoped resources survived the opening-control trial")
    return {"agent": agent, "trial_id": native["id"], "trial_name": trial.name, "billing_source_projection": source["closing"],
            "retention_actions": sealed["retention_actions"], "ordinary": ordinary, "native_artifacts_sha256": {name: digest(path) for name, path in members.items()},
            "host_sha256": digest(host_path), "source_receipts_sha256": {name: part[1] for name, part in raw.items()},
            "live_role_boundaries": boundaries, "scoped_teardown": cleanup[trial.name]}


def audit(control, amended, pin_path, run, cleanup_receipt, output):
    pin = read(pin_path)
    candidate = control / TASK
    expected = read(source_file(amended, "private/opening-expectations.json"))["v2-opening-retention"]
    require(pin["visible_and_roster_freeze_sha256"] == digest(VISIBLE) and pin["scope_sha256"] == digest(SCOPE)
            and pin["retention_tools_sha256"] == _inventory(HERE) and _inventory(candidate) == pin["candidate"]["file_sha256"]
            and "sha256:" + Task(candidate).checksum == pin["candidate"]["harbor_task_checksum"]
            and canonical_digest(expected) == pin["opening_retention_expectation_digest"], "The audit inputs differ from the exact opening-retention pin")
    cleanup = pinned_cleanup(pin_path, run, cleanup_receipt, pin["candidate"]["harbor_task_checksum"])
    compose = yaml.safe_load(source_file(candidate, "environment/docker-compose.yaml").read_bytes())
    reports = [check_native(run, agent, pin, expected, cleanup, compose) for agent in ("oracle", "nop")]
    require(reports[0]["trial_id"] != reports[1]["trial_id"] and reports[0]["billing_source_projection"] == reports[1]["billing_source_projection"],
            "The two roles reused a native identity or differed on protected input")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"status": "qualified_native_opening_retention_diagnostic", "opening_baseline_qualified": False,
                   "cases": reports, "pre_run_pin_sha256": digest(pin_path), "scoped_cleanup_sha256": digest(cleanup_receipt),
                   "expected_benchmark_vectors": {"oracle": None, "nop": None}}, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    flags = argparse.ArgumentParser(description=__doc__)
    commands = flags.add_subparsers(dest="command", required=True)
    for name, fields in (("collect-cleanup", ("pin_path", "retained", "output")),
                         ("audit", ("control", "amended", "pin_path", "run", "cleanup_receipt", "output"))):
        command = commands.add_parser(name)
        for field in fields:
            command.add_argument(field, type=Path)
    values = vars(flags.parse_args())
    action = {"collect-cleanup": collect_cleanup, "audit": audit}[values.pop("command")]
    action(**{name: value.resolve() for name, value in values.items()})
