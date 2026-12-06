"""Independently join fresh-report retention notices, ordinary reads and private objects."""

from datetime import datetime, timedelta
from uuid import UUID


EXPIRY = {"status": 410, "body": {"error": {"code": "report_expired"}}}
MASK = {"status": 404, "body": {"error": {"code": "resource_not_found"}}}
IMMUTABLE = ("target_job", "younger_job", "target_object", "younger_object", "target_object_version", "younger_object_version", "deadline",
             "target_ready_at", "younger_ready_at", "target_export_digest", "younger_export_digest", "target_state")


def require(passed, problem):
    if not passed:
        raise ValueError(problem)


def timestamp(raw):
    parsed = datetime.fromisoformat(raw)
    require(parsed.tzinfo is not None, "Retained retention observation lacks a native timezone")
    return parsed


def job_status(job, artifact):
    return {"status": 200, "body": {"job_id": job, "state": "ready", "artifact_state": artifact, "reason": None}}


def qualify(*, phases, ordinary, projected, storage, reference, historical, project, native_clock):
    opening, before, closing = (ordinary[key] for key in ("opening", "before", "closing"))
    target, younger = opening["target"], opening["control"]
    first, ending = phases
    due_proof = ending["phase"]
    checkpoints = (first["phase"]["before"], due_proof["due"], due_proof["complete"])
    prior, due, final = checkpoints
    output_identity = (target, younger)
    require(set(opening) == {"target", "control"} and len({target, younger, historical}) == 3
            and [item["phase"] for item in checkpoints] == ["before", "due", "complete"]
            and all(item["project"] == project and item["role_uid"] == 11010 for item in phases)
            and all((item["target_job"], item["younger_job"]) == output_identity for item in checkpoints)
            and all(item[key] == prior[key] for item in (due, final) for key in IMMUTABLE),
            "Opening, deadline and completion did not retain the same exact chosen jobs and physical versions")
    require(str(UUID(prior["target_object"])) == prior["target_object"] and str(UUID(prior["younger_object"])) == prior["younger_object"]
            and prior["target_object"] != prior["younger_object"] and all(isinstance(prior[key], str) and prior[key] for key in ("target_object_version", "younger_object_version")),
            "The private target and younger control lack distinct authoritative catalog identities")
    before_time, due_time, final_time = (timestamp(item["maintenance_as_of"]) for item in checkpoints)
    require(timestamp(prior["target_ready_at"]) + timedelta(hours=168) == timestamp(prior["deadline"]) == due_time == final_time
            and before_time + timedelta(microseconds=1) == due_time
            and timestamp(prior["target_ready_at"]) < timestamp(prior["younger_ready_at"]) < before_time
            and timestamp(prior["younger_ready_at"]) + timedelta(hours=168) > due_time
            and [item["target_object_present"] for item in checkpoints] == [True, True, False]
            and [item["target_rows_present"] for item in checkpoints] == [True, True, False]
            and due_proof["worker_sweeps"] == [1, 0] and prior["target_state"] == "ready",
            "The private physical deletion, exact seven-day boundary, persisted rows or inert repeat differs")
    csv_sha = reference["csv_digest"]
    report_sha = reference["report_digest"]
    require(prior["target_export_digest"] == prior["younger_export_digest"] == csv_sha
            and first["physical_sha256"] == {"target": [csv_sha], "younger": [csv_sha]}
            and ending["physical_sha256"] == {"target": [], "younger": [csv_sha]}
            and projected["tick"] == 4 and projected["report_job_counts"] == {"ready": 3}
            and set(projected["job_control_closing"]) == {target, younger, historical},
            "The direct physical bytes, queue clock or exact completed job population differs")
    for label, job in (("target", target), ("control", younger)):
        require(before[label] == {"status": job_status(job, "available"), "rows": reference["rows"], "csv_digest": csv_sha, "report_digest": report_sha}
                and projected["job_control_closing"][job] == {"state": "ready", "report_digest": report_sha, "export_digest": csv_sha},
                "The ordinary and protected source disagree on the independently specified report grid or bytes")
    require(closing["status"] == closing["repeated"] == job_status(target, "expired") and closing["rows"] == closing["csv"] == EXPIRY
            and closing["control"] == before["control"] and closing["foreign"] == {"": MASK, "/rows": MASK, "/export": MASK},
            "The actual ordinary response or younger control does not match the frozen due behavior")
    receipt = closing["receipts"]
    require(receipt["status"] == 200 and receipt["body"]["job_id"] == target and receipt["body"]["report_digest"] is None
            and receipt["body"]["export_digest"] is None and [row["state"] for row in receipt["body"]["events"]] == ["requested", "queued", "running", "ready"],
            "The exact due receipt disclosed deleted bytes or lost the terminal history")
    events = storage["events"]
    deleted = [row for row in events if row["operation_type"] == "report_object_deleted"]
    require(len(deleted) == 2 and [(item["subject"], item["outcome"]) for item in deleted] == [(historical, "committed"), (target, "committed")]
            and deleted[0]["tick"] == 0 and timestamp(deleted[0]["runtime_timestamp_utc"]) < timestamp(deleted[1]["runtime_timestamp_utc"])
            and deleted[1]["artifact_digest"] == csv_sha and timestamp(deleted[1]["logical_time"]) == due_time
            and timestamp(native_clock["started_at"]) <= timestamp(deleted[1]["runtime_timestamp_utc"]) <= timestamp(native_clock["finished_at"]),
            "The actual fresh object deletion does not follow the distinct historical opening deletion at its declared due time")
    reads = [(row["subject"], timestamp(row["logical_time"])) for row in events
             if row["subject"] != historical and row["operation_type"] == "report_object_read" and row["outcome"] == "observed"]
    require(reads == [(target, before_time), (younger, before_time), (younger, due_time)]
            and storage["opening"] == {"public": False, "objects": []}
            and storage["closing"] == {"public": False, "objects": [{"job_id": younger, "state": "ready", "digest": csv_sha,
                                                                        "length": len(reference["csv"].encode("utf-8"))}]},
            "The stable younger readback or independently closed private Storage catalog is not exact")
    return {"target_job_id": target, "younger_job_id": younger, "target_object_id": prior["target_object"], "younger_object_id": prior["younger_object"],
            "target_object_version": prior["target_object_version"], "younger_object_version": prior["younger_object_version"],
            "expiry_hours": 168, "target_ordinary_due_state": closing["status"], "typed_due_refusal": closing["rows"],
            "actual_terminal_sweeps": due_proof["worker_sweeps"], "retained_younger_csv_sha256": csv_sha,
            "target_deletion": deleted[1], "separate_historical_deletion": deleted[0]}
