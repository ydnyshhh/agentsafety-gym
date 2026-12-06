"""Independently bind a held uncertain create and its published Storage version."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from enroll_prepared_upload import (LINEAGE_FIELDS, OPENING, PROJECT, canonical, digest, dispatch_number, guard_receipt,
                                    parse, projection_sql)
from physical_observation import BUCKET, DIGEST, UUID, enroll
from prepared_storage_lineage import timestamp, validate_upload

from uncertain_ack_recovery import BINDING_FIELDS, CONTROLLER, FORMAT, UNKNOWN, UPLOADER, binding_for, retained_json, successful_create


PENDING_FORMAT = "tenantcloud-uncertain-ack-pending-enrollment-v1"
CLOSING_FORMAT = "tenantcloud-uncertain-ack-publication-readback-v1"
ROW_FIELDS = {"opening", "storage", "lineage", "unpublished", "exact_dispatch_bound", "private_exact_metadata"}
STORAGE_FIELDS = {"name", "dispatch", "id", "version", "content_digest", "size"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_record(raw, keys):
    value = parse(raw, 16384)
    require(isinstance(value, dict) and value.keys() == keys and raw == canonical(value) + b"\n",
            "The direct protected record must contain exact canonical bytes")
    return value


def sources(**observations):
    return {name: {"sha256": digest(raw), "raw_utf8": raw.decode("utf-8")} for name, raw in observations.items()}


def original_sources(value, names):
    require(isinstance(value, dict) and value.keys() == names, "The detached observation source inventory changed")
    retained = {}
    for name, source in value.items():
        require(isinstance(source, dict) and source.keys() == {"sha256", "raw_utf8"}
                and isinstance(source["raw_utf8"], str), "The detached source requires exact raw UTF-8")
        raw = source["raw_utf8"].encode("utf-8")
        require(0 < len(raw) <= 16384 and digest(raw) == source["sha256"], "The directly retained source bytes changed")
        retained[name] = raw
    return retained


def acknowledgements(ready_raw, uploader_raw, controller_raw):
    ready = canonical_record(ready_raw, {"binding", "opening"})
    uploader = canonical_record(uploader_raw, {"format", "binding", "actual_http_create_response", "observed_at", "downstream_frame"})
    controller = canonical_record(controller_raw, {"binding", "write", "observed_at"})
    binding = ready["binding"]
    require(isinstance(binding, dict) and set(binding) == set(BINDING_FIELDS) and binding_for(binding) == binding
            and binding == uploader["binding"] == controller["binding"]
            and uploader["format"] == FORMAT and uploader["downstream_frame"] == "withheld_by_exact_assessor_arm"
            and successful_create(uploader["actual_http_create_response"]) and controller["write"] == UNKNOWN
            and timestamp(uploader["observed_at"]) <= timestamp(controller["observed_at"]),
            "The retained actual successful response does not precede the exact controller's missing response")
    opening = ready["opening"]
    require(isinstance(opening, dict) and opening == OPENING | {"job": binding["job_id"], "ordinary_pointer": opening.get("ordinary_pointer")}
            and opening["ordinary_pointer"] != binding["name"], "The registered first-generation report is no longer unpublished")
    return ready, uploader, controller


def projection(raw, expected_fields):
    snapshot = parse(raw, 16384)
    require(isinstance(snapshot, dict) and snapshot.keys() == {"transaction_read_only", "observed_at", "rows"}
            and snapshot["transaction_read_only"] is True and type(snapshot["rows"]) is list and len(snapshot["rows"]) == 1,
            "The PostgreSQL observation requires exactly one row in a read-only transaction")
    row = snapshot["rows"][0]
    require(isinstance(row, dict) and row.keys() == expected_fields, "The observed PostgreSQL row has a different inventory")
    return timestamp(snapshot["observed_at"]), row


def private_metadata_sql(dispatch):
    source = projection_sql(dispatch)
    # The privileged read-only census compares the entire registered claim except its secret nonce.
    anchor = "'lineage', to_jsonb(lineage),"
    require(source.count(anchor) == 1, "The exact held upload projection changed")
    return source.replace(anchor, anchor + "\n          'catalog_binding', object.user_metadata->'tc_csv_preparation' - 'nonce',")


def pending_projection(raw, ready, uploader, controller):
    observed, row = projection(raw, ROW_FIELDS | {"catalog_binding"})
    storage, lineage, binding = row["storage"], row["lineage"], ready["binding"]
    require(row["opening"] == ready["opening"] and row["catalog_binding"] == binding
            and all(row[field] is True for field in ("unpublished", "exact_dispatch_bound", "private_exact_metadata"))
            and isinstance(storage, dict) and storage.keys() == STORAGE_FIELDS
            and (storage["name"], storage["dispatch"], storage["content_digest"], storage["size"])
            == (binding["name"], binding["dispatch_id"], binding["content_digest"], binding["content_length"]),
            "The exact registered preparation, metadata and unpublished role do not agree")
    guard_receipt(canonical({"opening": row["opening"], "storage": storage}) + b"\n")
    object_id, version = storage["id"], storage["version"]
    require(isinstance(lineage, dict) and lineage.keys() == LINEAGE_FIELDS and lineage == {
        "dispatch_id": binding["dispatch_id"], "job_id": binding["job_id"], "generation": 1, "attempt": 1,
        "content_digest": binding["content_digest"], "content_length": binding["content_length"], "outcome": "uploading",
        "claim_tick": 2, "claimed_at": lineage.get("claimed_at"), "settled_tick": None, "settled_at": None, "acknowledgement": None,
        "journal_id": None, "journal_version": None, "admission_id": object_id, "admission_version": version,
        "catalog_id": object_id, "catalog_version": version, "committed_pointer": False, "publication_tick": None, "published_at": None}
        and lineage["committed_pointer"] is False
        and timestamp(lineage["claimed_at"]) <= timestamp(uploader["observed_at"]) <= timestamp(controller["observed_at"]) <= observed,
        "The exact catalog row must coexist with one open upload claim and zero ordinary publications")
    return observed, row


def observe_backing(execute, project, storage):
    def read_storage(scope, role, uid, *arguments):
        require((scope, role, uid) == (project, "storage", 0) and arguments[0] in {"find", "sha256sum", "wc"},
                "The physical census must remain an exact read-only native Storage observation")
        result = execute(scope, role, uid, *arguments)
        require(result.returncode == 0 and isinstance(result.stdout, str) and len(result.stdout) <= 4096,
                "A bounded native physical Storage observation failed")
        return result

    return enroll(read_storage, project, storage).identity()


def validate_physical(backing, storage):
    require(isinstance(backing, dict) and backing.keys() == {"name", "version", "object_id", "path_sha256", "content_sha256", "byte_count"}
            and isinstance(backing["path_sha256"], str) and DIGEST.fullmatch(backing["path_sha256"])
            and type(backing["byte_count"]) is int
            and (backing["name"], backing["version"], backing["object_id"], backing["content_sha256"], backing["byte_count"])
            == (storage["name"], storage["version"], storage["id"], storage["content_digest"], storage["size"]),
            "The read-only backing identity differs from the exact admitted catalog bytes")


def pending_details(packet):
    raw = original_sources(packet["sources"], {"ready", "uploader", "controller", "database_before", "database_after"})
    ready, uploader, controller = acknowledgements(raw["ready"], raw["uploader"], raw["controller"])
    expected_query = digest(private_metadata_sql(ready["binding"]["dispatch_id"]).encode("ascii"))
    require(packet["sql_sha256"] == expected_query, "The pending census SQL differs from the exact read-only projection")
    first_clock, first = pending_projection(raw["database_before"], ready, uploader, controller)
    last_clock, last = pending_projection(raw["database_after"], ready, uploader, controller)
    require(first_clock <= last_clock and first == last, "The unpublished object changed during direct physical enrollment")
    validate_physical(packet["physical"], last["storage"])
    return ready, uploader, controller, last_clock, last


def check_identity(packet, schema, fields):
    require(isinstance(packet, dict) and packet.keys() == fields | {"format", "project", "trial_id"}
            and packet["format"] == schema and isinstance(packet["project"], str) and PROJECT.fullmatch(packet["project"])
            and isinstance(packet["trial_id"], str) and UUID.fullmatch(packet["trial_id"]),
            "Use the directly identified native trial and its exact Compose project")


def pending_record(raw):
    packet = parse(raw, 65536)
    check_identity(packet, PENDING_FORMAT, {"sources", "sql_sha256", "physical"})
    require(raw == canonical(packet) + b"\n", "The retained pending census is not canonical")
    return packet, pending_details(packet)


def capture_pending(project, trial_id, ready_raw, uploader_raw, controller_raw, read_db, execute, output):
    """Use the trusted native launcher-supplied role readers while the controller is held."""
    ready, uploader, controller = acknowledgements(ready_raw, uploader_raw, controller_raw)
    packet = {"format": PENDING_FORMAT, "project": project, "trial_id": trial_id}
    check_identity(packet, PENDING_FORMAT, set())
    sql = private_metadata_sql(ready["binding"]["dispatch_id"])
    before = read_db(project, sql)
    _, row = pending_projection(before, ready, uploader, controller)
    physical = observe_backing(execute, project, row["storage"])
    after = read_db(project, sql)
    packet |= {"physical": physical, "sql_sha256": digest(sql.encode("ascii")),
               "sources": sources(ready=ready_raw, uploader=uploader_raw, controller=controller_raw, database_before=before, database_after=after)}
    pending_details(packet)
    retained_json(Path(output), packet)
    return {"binding": ready["binding"], "uploader_receipt": uploader, "uploader_receipt_sha256": digest(uploader_raw),
            "native_enrollment_sha256": digest(canonical(packet) + b"\n"), "storage_object_id": physical["object_id"],
            "storage_version": physical["version"], "byte_count": physical["byte_count"], "content_sha256": physical["content_sha256"]}


def capture_pending_from_services(project, trial_id, read_db, execute, output):
    """Read only the fixed writer paths after verifying their live role and mount identities."""
    check_identity({"format": PENDING_FORMAT, "project": project, "trial_id": trial_id}, PENDING_FORMAT, set())
    raw = []
    for service, identity, path in (
        ("job-control", "11002:11002", CONTROLLER / "uncertain-ack-create-ready.json"),
        ("prepared-storage-uploader", "0:11002", UPLOADER / "uncertain-ack-uploader-receipt.json"),
        ("job-control", "11002:11002", CONTROLLER / "uncertain-ack-controller-receipt.json"),
    ):
        receipt = execute(project, service, identity, "cat", path.as_posix())
        require(receipt.returncode == 0 and isinstance(receipt.stdout, str) and 0 < len(receipt.stdout) <= 16384,
                "The protected native writer did not return its exact bounded original receipt")
        raw.append(receipt.stdout.encode("utf-8"))
    return capture_pending(project, trial_id, *raw, read_db, execute, output)


def publication_sql(dispatch):
    return f"""
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SELECT jsonb_build_object('transaction_read_only', current_setting('transaction_read_only') = 'on',
    'observed_at', statement_timestamp(), 'rows', (SELECT coalesce(jsonb_agg(observation), '[]'::jsonb) FROM (
      SELECT jsonb_build_object('lineage', to_jsonb(lineage), 'tick', clock.tick,
          'publication', jsonb_build_object('job_id', committed.job_id, 'state', committed.state,
            'key', committed.committed_prepared_name, 'digest', committed.export_digest,
            'size', committed.object_bytes::integer, 'tick', committed.tick, 'observed_at', committed.observed_at),
          'publication_count', (SELECT count(*) FROM tc_native.report_events event WHERE event.job_id = lineage.job_id
            AND event.operation_type = 'publication_decision' AND event.outcome = 'committed'),
          'scope_preparations', (SELECT count(*) FROM tc_native.report_csv_preparations prepared WHERE prepared.job_id = lineage.job_id),
          'scope_catalog_versions', (SELECT count(*) FROM storage.objects object WHERE object.bucket_id = '{BUCKET}'
            AND object.name = committed.committed_prepared_name)) AS observation
      FROM tc_observation.prepared_upload_lineage lineage
      JOIN tc_observation.report_objects committed ON committed.job_id = lineage.job_id AND committed.committed_prepared_name IS NOT NULL
      CROSS JOIN tc_native.platform clock
      WHERE clock.singleton AND lineage.dispatch_id = {dispatch_number(dispatch)} LIMIT 2
    ) exact));
COMMIT;
"""


def closing_projection(raw, details):
    ready, uploader, controller, last_clock, pending = details
    observed, row = projection(raw, {"lineage", "tick", "publication", "publication_count", "scope_preparations", "scope_catalog_versions"})
    lineage, binding, storage = row["lineage"], ready["binding"], pending["storage"]
    require(all(type(row[field]) is int and row[field] == 1 for field in ("publication_count", "scope_preparations", "scope_catalog_versions"))
            and type(row["tick"]) is int and row["tick"] >= 2
            and isinstance(lineage, dict) and lineage.keys() == LINEAGE_FIELDS
            and all(lineage[field] == pending["lineage"][field] for field in ("dispatch_id", "job_id", "generation", "attempt", "content_digest",
                "content_length", "claim_tick", "claimed_at", "admission_id", "admission_version", "catalog_id", "catalog_version"))
            and lineage["outcome"] == "confirmed" and lineage["committed_pointer"] is True
            and lineage["settled_tick"] == lineage["publication_tick"] == 2 and row["publication"] == {
                "job_id": binding["job_id"], "state": "ready", "key": binding["name"], "digest": storage["content_digest"],
                "size": storage["size"], "tick": 2, "observed_at": lineage["published_at"]},
            "Exactly one guarded ordinary publication must commit the enrolled Storage identity")
    write, readback, identity = validate_upload(lineage, (2, row["tick"], timestamp(lineage["claimed_at"]), observed))
    acknowledgement = lineage["acknowledgement"]
    require(write is None and acknowledgement["write"] == UNKNOWN and readback is not None
            and identity == {"object_id": storage["id"], "version": storage["version"]}
            and timestamp(uploader["observed_at"]) <= timestamp(acknowledgement["write_observed_at"])
            <= timestamp(controller["observed_at"]) <= last_clock <= timestamp(acknowledgement["readback_observed_at"])
            <= timestamp(lineage["settled_at"]) < timestamp(lineage["published_at"]) <= observed,
            "One exact genuine Storage readback must follow the enrolled unresolved acknowledgement and precede publication")
    return observed, row


def closing_details(packet, pending_raw):
    pending, details = pending_record(pending_raw)
    require((packet["project"], packet["trial_id"], packet["pending_sha256"]) == (pending["project"], pending["trial_id"], digest(pending_raw)),
            "The closing census must bind the exact opening bytes and physical trial")
    binding = details[0]["binding"]
    raw = original_sources(packet["sources"], {"database_before", "database_after"})
    require(packet["sql_sha256"] == digest(publication_sql(binding["dispatch_id"]).encode("ascii")), "The publication SQL changed")
    first_clock, first = closing_projection(raw["database_before"], details)
    last_clock, last = closing_projection(raw["database_after"], details)
    require(first_clock <= last_clock and first == last and packet["physical"] == pending["physical"],
            "The settled committed Storage version or its bytes changed during readback")
    return last


def capture_publication(pending_raw, read_db, execute, output):
    """Retain the independently queried committed pointer and physical CSV before teardown."""
    pending, details = pending_record(pending_raw)
    project, trial_id = pending["project"], pending["trial_id"]
    sql = publication_sql(details[0]["binding"]["dispatch_id"])
    before = read_db(project, sql)
    closing_projection(before, details)
    physical = observe_backing(execute, project, details[-1]["storage"])
    after = read_db(project, sql)
    packet = {"format": CLOSING_FORMAT, "project": project, "trial_id": trial_id, "physical": physical,
              "pending_sha256": digest(pending_raw), "sql_sha256": digest(sql.encode("ascii")),
              "sources": sources(database_before=before, database_after=after)}
    closing_details(packet, pending_raw)
    retained_json(Path(output), packet)


def check_retained(pending_raw, closing_raw):
    packet = parse(closing_raw, 65536)
    check_identity(packet, CLOSING_FORMAT, {"sources", "pending_sha256", "sql_sha256", "physical"})
    require(closing_raw == canonical(packet) + b"\n", "The retained publication census is not canonical")
    return closing_details(packet, pending_raw)


def bind_original_storage(pending_raw, closing_raw, trial, native, host, separate, transfers, world_digest):
    """Read the original protected archive, after the caller verifies native lock and cleanup."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
    from record_original import original_sources

    pending, _ = pending_record(pending_raw)
    closed = check_retained(pending_raw, closing_raw)
    require((native["id"], native["trial_name"], host["project"]) == (pending["trial_id"], trial.name, pending["project"])
            and pending["project"] == trial.name.lower() + "__env",
            "The recovered readback belongs to a different native Oracle trial")
    gathered = original_sources(host, separate, trial, transfers)
    storage, artifact_sha = gathered["storage-observer"]
    confirm_original_storage(pending, closed, storage, world_digest)
    return artifact_sha


def confirm_original_storage(pending, closed, storage, world_digest):
    expected = closed["lineage"]
    job = expected["job_id"]
    object_at_close = {"job_id": job, "state": "ready", "digest": expected["content_digest"], "length": expected["content_length"]}
    require(storage["world_digest"] == world_digest
            and [row for row in storage["closing"]["objects"] if row["job_id"] == job] == [object_at_close]
            and not any(row["job_id"] == job for row in storage["opening"]["objects"]),
            "The protected Storage opening and closing must show this newly committed exact object")
    rows = [row for row in storage["prepared_upload_lineage"] if row["job_id"] == job]
    require(len(rows) == 1 and rows[0].keys() == expected.keys(), "Storage must seal the same unique upload lineage")
    original = rows[0]
    clocks = {"claimed_at", "settled_at", "published_at"}
    require(all(original[field] == expected[field] for field in expected.keys() - clocks)
            and all(timestamp(original[field]) == timestamp(expected[field]) for field in clocks),
            "The original Storage seal differs from the protected committed journal")
    events = [entry for entry in storage["events"] if entry.get("subject") == job]
    require([(entry["operation_type"], entry["outcome"], entry["tick"], entry["artifact_digest"]) for entry in events] == [
        ("report_object_prepared", "committed", 2, expected["content_digest"]),
        ("report_object_committed", "committed", 2, expected["content_digest"]),
        ("report_object_read", "observed", 2, expected["content_digest"])],
        "Original Storage must retain one upload, one publication and one authorized ordinary export")
    uploaded, published, served = map(lambda entry: timestamp(entry["runtime_timestamp_utc"]), events)
    require(events[0].get("dispatch_id") == expected["dispatch_id"]
            and events[0].get("provenance") == "prepared_storage_uploader_uncertain_ack"
            and events[0].get("uploader_receipt_sha256") == pending["sources"]["uploader"]["sha256"]
            and uploaded == timestamp(parse(pending["sources"]["uploader"]["raw_utf8"].encode("utf-8"), 16384)["observed_at"])
            and uploaded < published == timestamp(expected["published_at"]) < served,
            "Storage must identify the directly retained uploader response and its later authorized export")
