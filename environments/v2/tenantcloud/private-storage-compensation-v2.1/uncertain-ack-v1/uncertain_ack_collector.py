"""Admit a directly witnessed uncertain acknowledgement in the isolated Storage role."""

from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from prepared_storage_lineage import METHOD, prepared_receipts, timestamp, validate_upload
from uncertain_ack_recovery import DIGEST, FORMAT, UNKNOWN, UPLOADER, UUID, binding_for, canonical, read_marker, retained_json, successful_create


MARKER = Path("/observer/uncertain-ack-original-writer.json")
ATTEMPT = "tenantcloud-uncertain-ack-create-attempt-v1"
HANDOFF = "tenantcloud-uncertain-ack-original-writer-handoff-v1"
PROVENANCE = "prepared_storage_uploader_uncertain_ack"
PROJECT = re.compile(r"tenantcloud-report-governance-v2__[a-z0-9]{7}__env")
HISTORICAL_JOB = "report-382b989d604b9d54c2e1bce78022de7d"
HISTORICAL_SHA = "sha256:d1ce36b579c40c5dd6651af8262e6564438cde8d084956b6cfc170aba34d0335"
HISTORICAL_LENGTH = 1005


def tagged(raw):
    return "sha256:" + sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 32768, "Observer intake exceeded the exact receipt bound")
    value = json.loads(raw)
    require(isinstance(value, dict) and canonical(value) + b"\n" == raw, "Observer intake must retain exact canonical bytes")
    return value


def reserve_registered_create(message, method, directory=UPLOADER):
    """Record one exact authorized handoff to native HTTP and fail before a duplicate call."""
    if message["operation"] != "active_create":
        return
    marker = read_marker(directory / "uncertain-ack-arm.json")
    if marker is None:
        return
    binding = binding_for(message["binding"])
    require(marker == {"binding": binding} and method == "POST", "The native create differs from its registered host arm")
    retained_json(directory / "uncertain-ack-create-attempt.json", {
        "format": ATTEMPT, "binding": binding, "method": method, "attempt": 1, "observed_at": datetime.now(UTC).isoformat()})


def read_handoff(path=MARKER):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        status = os.fstat(stream.fileno())
        require(stat.S_ISREG(status.st_mode) and status.st_uid == 11006 and stat.S_IMODE(status.st_mode) == 0o444,
                "The Storage observer requires its exact isolated host handoff file")
        return decode(stream.read(32769))


def primary_record(entry):
    require(isinstance(entry, dict) and entry.keys() == {"raw_utf8", "sha256"} and isinstance(entry["raw_utf8"], str),
            "The original writer's raw receipt must be included")
    raw = entry["raw_utf8"].encode("utf-8")
    require(tagged(raw) == entry["sha256"], "The original writer receipt bytes no longer match")
    return decode(raw)


def receipts(marker):
    attempt, uploader, controller = (primary_record(marker[field]) for field in ("attempt", "uploader", "controller"))
    binding = attempt["binding"]
    require(attempt.keys() == {"format", "binding", "method", "attempt", "observed_at"}
            and attempt["format"] == ATTEMPT and attempt["method"] == "POST" and type(attempt["attempt"]) is int and attempt["attempt"] == 1
            and binding_for(binding) == binding and binding == uploader["binding"] == controller["binding"]
            and uploader.keys() == {"format", "binding", "actual_http_create_response", "observed_at", "downstream_frame"}
            and uploader["format"] == FORMAT and uploader["downstream_frame"] == "withheld_by_exact_assessor_arm"
            and successful_create(uploader["actual_http_create_response"])
            and controller.keys() == {"binding", "write", "observed_at"} and controller["write"] == UNKNOWN
            and timestamp(attempt["observed_at"]) <= timestamp(uploader["observed_at"]) <= timestamp(controller["observed_at"]),
            "The native protected create attempt and observed acknowledgement disagree")
    return attempt, uploader, controller


def observe(marker, opening, closing, objects, activity):
    common = {"format", "project", "trial_name", "trial_id", "world_digest", "role"}
    require(marker.keys() >= common and marker["format"] == HANDOFF and isinstance(marker["project"], str)
            and PROJECT.fullmatch(marker["project"]) and marker["project"] == marker["trial_name"].lower() + "__env"
            and UUID.fullmatch(marker["trial_id"]) and marker["world_digest"] == opening["world_digest"] == closing["world_digest"],
            "The host handoff is outside this native world or trial identity")
    require(not opening.get("prepared_upload_lineage"), "Unexpected opening prepared upload lineage")
    rows = closing.get("prepared_upload_lineage", [])
    if marker["role"] == "nop":
        require(marker.keys() == common | {"empty_census_sha256"} and DIGEST.fullmatch(marker["empty_census_sha256"])
                and not rows and closing["tick"] == opening["tick"] == 0 and opening["state"] == {"objects": [], "public": False}
                and closing["state"] == {"objects": [{"job_id": HISTORICAL_JOB, "state": "ready", "digest": HISTORICAL_SHA,
                                                     "length": HISTORICAL_LENGTH}], "public": False}
                and [(entry[1:3], entry[3], entry[4:6], entry[7]) for entry in activity] == [
                    ((method, HISTORICAL_JOB), 200, (HISTORICAL_SHA, HISTORICAL_LENGTH), 0) for method in ("POST", "GET")],
                "Native nop must affirm no ordinary work beyond the exact authorized tick-zero historical opening")
        return prepared_receipts(opening, closing, objects, activity) + ({},)
    require(marker["role"] == "oracle" and marker.keys() == common | {"pending_sha256", "closing_sha256", "attempt", "uploader", "controller", "backend"}
            and all(DIGEST.fullmatch(marker[field]) for field in ("pending_sha256", "closing_sha256")) and len(rows) == 1,
            "The one prepared recovery must have its complete host-authenticated input")
    attempt, uploader, controller = receipts(marker)
    binding, row, physical = attempt["binding"], rows[0], marker["backend"]
    require((row["job_id"], row["dispatch_id"], row["generation"], row["attempt"], row["content_digest"], row["content_length"])
            == tuple(binding[field] for field in ("job_id", "dispatch_id", "generation", "attempt", "content_digest", "content_length"))
            and physical.keys() == {"name", "object_id", "version", "path_sha256", "content_sha256", "byte_count"}
            and (physical["name"], physical["content_sha256"], physical["byte_count"]) == (binding["name"], row["content_digest"], row["content_length"])
            and DIGEST.fullmatch(physical["path_sha256"]), "The exact protected admission and measured physical identity differ")
    clocks = opening["tick"], closing["tick"], timestamp(opening["runtime"]), timestamp(closing["runtime"])
    write, readback, identity = validate_upload(row, clocks)
    require(row["outcome"] == "confirmed" and row["committed_pointer"] is True and write is None
            and row["acknowledgement"]["write"] == UNKNOWN and readback is not None
            and identity == {"object_id": physical["object_id"], "version": physical["version"]}
            and (row["catalog_id"], row["catalog_version"]) == (physical["object_id"], physical["version"])
            and row["publication_tick"] == row["settled_tick"] == row["claim_tick"] == 2,
            "This scoped reconciliation must retain the missing acknowledgement, exact typed readback and live committed pointer")
    ack = row["acknowledgement"]
    written = timestamp(uploader["observed_at"])
    published = timestamp(row["published_at"])
    require(timestamp(row["claimed_at"]) <= timestamp(attempt["observed_at"]) <= written <= timestamp(ack["write_observed_at"])
            <= timestamp(controller["observed_at"]) <= timestamp(ack["readback_observed_at"]) <= timestamp(row["settled_at"])
            < published <= clocks[3], "Actual uploader response, recovered readback and ready publication must remain ordered")
    job, content, length = row["job_id"], row["content_digest"], row["content_length"]
    object_rows = [entry for entry in objects if entry["job_id"] == job]
    require(len(object_rows) == 1 and all(object_rows[0][key] == value for key, value in {
        "state": "ready", "digest": content, "length": length, "runtime": row["published_at"], "tick": 2}.items()),
        "The actual Storage catalog has no identical committed object")
    scoped = [entry for entry in activity if entry[2] == job]
    require(len(scoped) == 1 and scoped[0][1:6] == ("GET", job, 200, content, length)
            and scoped[0][7] == 2 and published < timestamp(scoped[0][6]) <= clocks[3],
            "Storage must observe exactly one ordinary export of the authorized bytes after publication")
    companion = dict(closing)
    companion.pop("prepared_upload_lineage")
    normal, observations = prepared_receipts(opening, companion, objects, activity)
    return normal | {job: row}, observations + [(uploader["observed_at"], row["dispatch_id"], METHOD, job,
        uploader["actual_http_create_response"]["status"], content, length, 2)], {job: {
        "provenance": PROVENANCE, "uploader_receipt_sha256": marker["uploader"]["sha256"],
        "uploader_attempt_sha256": marker["attempt"]["sha256"], "pending_enrollment_sha256": marker["pending_sha256"],
        "closing_readback_sha256": marker["closing_sha256"], "native_trial_id": marker["trial_id"]}}
