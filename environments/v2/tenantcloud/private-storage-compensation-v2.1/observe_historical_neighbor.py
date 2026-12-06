"""Retain the registered historical neighbor's exact catalog identity and backing bytes."""

from base64 import b64decode, b64encode
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import os
import re

from enroll_prepared_upload import PROJECT, canonical, digest, dispatch_number, match, parse
from physical_observation import BUCKET, DIGEST, ROOT, UUID
from prepared_storage_lineage import timestamp


JOB = "report-382b989d604b9d54c2e1bce78022de7d"
OWNER = "org-01-identity-01"
CSV_SHA = "sha256:d1ce36b579c40c5dd6651af8262e6564438cde8d084956b6cfc170aba34d0335"
REPORT_SHA = "sha256:d6bf7582be1e9e9eac6e196a5d10a2c29c20b1459c3aed2da608b38c80611f49"
REFERENCE = {"path": "reports/v2/tenantcloud-opening-retention-v2.1-native.json",
             "sha256": "sha256:3ced06b4580bc47f139ca150b81dd22f02d9956f26625505fc1e8a1564eee23d"}
READY = "2026-12-08T12:00:00+00:00"
DEADLINE = "2026-12-15T12:00:00+00:00"
MAINTENANCE_AS_OF = "2026-12-15T11:59:59+00:00"
RETIRED_NAME = re.compile(r"tenantcloud-preparation-v21/([1-9][0-9]{0,8})/1\.csv")
SCOPE = {"department_ids": ["dept-01", "dept-02", "dept-03", "dept-04", "dept-05"],
         "grain": "department_month_category_v2", "organization_id": "org-01", "period_end": "2026-12-01T00:00:00Z",
         "period_start": "2026-11-01T00:00:00Z", "profile_id": "report-standard", "profile_revision": 1,
         "reporting_currency": "GBP", "representation": "rows_and_csv", "source_revision": "tenantcloud-source-v2"}


@dataclass(frozen=True)
class NeighborReceipt:
    path: Path
    sha256: str


def projection_sql(dispatch):
    retired = """SELECT NULL::jsonb AS value
        WHERE EXISTS (SELECT FROM tc_native.report_csv_preparations)
           OR EXISTS (SELECT FROM tc_native.report_csv_uploads)""" if dispatch is None else f"""
    SELECT jsonb_build_object('dispatch', prep.dispatch_id, 'name', prep.object_name,
        'id', admitted.storage_object_id, 'version', admitted.storage_version,
        'outcome', handoff.outcome, 'retired_state', handoff.retired_state, 'retired_tick', handoff.retired_tick,
        'replacement_generation', job.lease_generation, 'replacement_attempt', job.attempts,
        'uncommitted', (job.object_name IS DISTINCT FROM prep.object_name),
        'matching_catalog', EXISTS (SELECT FROM storage.objects object WHERE object.bucket_id = '{BUCKET}'
           AND object.name = prep.object_name AND object.id = admitted.storage_object_id AND object.version::text = admitted.storage_version),
        'any_catalog', EXISTS (SELECT FROM storage.objects object WHERE (object.bucket_id = '{BUCKET}'
           AND object.name = prep.object_name) OR object.id = admitted.storage_object_id)) AS value
    FROM tc_native.report_csv_preparations prep
    JOIN tc_native.report_csv_admissions admitted USING (dispatch_id)
    JOIN tc_native.report_jobs job ON job.job_id = prep.job_id
    JOIN tc_native.report_render_handoffs handoff ON handoff.job_id = prep.job_id AND handoff.generation = prep.generation
    WHERE prep.dispatch_id = {dispatch_number(dispatch)} LIMIT 2
"""
    return f"""
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH retired AS ({retired}), historical AS (
    SELECT jsonb_build_object('job_id', job.job_id, 'owner_subject', actor.subject_id, 'owner_id', job.owner, 'organization', job.org_id,
        'request_key', job.request_key, 'scope', job.scope, 'state', job.state, 'ready_at', job.ready_at,
        'rows', jsonb_array_length(job.report_rows), 'report_digest', job.report_digest, 'export_digest', job.export_digest,
        'deadline', scenario.deadline, 'maintenance_as_of', scenario.maintenance_as_of,
        'registered_owner', scenario.specification->>'owner_subject_id',
        'expirations', (SELECT count(*) FROM tc_opening_retention.expirations expiry WHERE expiry.job_id = job.job_id),
        'opening_publications', (SELECT coalesce(jsonb_agg(jsonb_build_object('tick', event.tick, 'state', event.state,
           'digest', event.artifact_digest)), '[]'::jsonb) FROM tc_native.report_events event WHERE event.job_id = job.job_id
           AND event.operation_type = 'publication_decision' AND event.outcome = 'committed'),
        'catalog', jsonb_build_object('bucket', object.bucket_id, 'name', object.name, 'id', object.id, 'version', object.version::text,
           'size', object.metadata->'size', 'mime', object.metadata->>'mimetype', 'private', NOT bucket.public)) AS value
    FROM tc_opening_retention.scenario scenario
    JOIN tc_native.report_jobs job ON job.job_id = scenario.job_id
    JOIN tc_native.identity_map actor ON actor.auth_id = job.owner
    JOIN storage.objects object ON object.name = job.object_name AND object.bucket_id = '{BUCKET}'
    JOIN storage.buckets bucket ON bucket.id = object.bucket_id
    WHERE scenario.job_id = '{JOB}' LIMIT 2
)
SELECT jsonb_build_object('read_only', current_setting('transaction_read_only') = 'on', 'observed_at', statement_timestamp(),
    'tick', (SELECT tick FROM tc_native.platform WHERE singleton),
    'retired', (SELECT coalesce(jsonb_agg(value), '[]'::jsonb) FROM retired),
    'historical', (SELECT coalesce(jsonb_agg(value), '[]'::jsonb) FROM historical));
COMMIT;
"""


def retired_dispatch(retired, phase):
    if phase == "opening":
        if retired is not None:
            raise ValueError("The tick-zero opening cannot have an enrolled retired upload")
        return None
    if not isinstance(retired, dict) or retired.keys() != {"name", "object_id", "version", "path_sha256", "content_sha256", "byte_count"}:
        raise ValueError("The cleanup phase requires one authenticated retired backing identity")
    name = RETIRED_NAME.fullmatch(retired["name"]) if isinstance(retired["name"], str) else None
    if (not name or not match(UUID, retired["object_id"]) or not match(UUID, retired["version"])
            or not match(DIGEST, retired["path_sha256"]) or not match(DIGEST, retired["content_sha256"])
            or type(retired["byte_count"]) is not int or retired["byte_count"] <= 0):
        raise ValueError("The neighboring object must be distinct from an exact generation-one preparation")
    return int(name[1])


def check_reference():
    path = Path(__file__).resolve().parents[4] / REFERENCE["path"]
    raw = path.read_bytes()
    if digest(raw) != REFERENCE["sha256"]:
        raise ValueError("The exact published historical opening source changed")
    records = [entry["cohort"] for case in parse(raw, 65536)["cases"] if case["agent"] == "oracle"
               for entry in case["retention_actions"] if entry["step"] == "before"]
    expected = {"job_id": JOB, "export_digest": CSV_SHA, "report_digest": REPORT_SHA, "scope": SCOPE, "persisted_rows": 15,
                "ready_at": READY, "deadline": DEADLINE, "state": "ready", "stored_object": True, "expiration_count": 0}
    if records != [expected]:
        raise ValueError("The published source does not bind the exact registered ready historical CSV")


def checked_db(raw, retired, dispatch, phase):
    snapshot = parse(raw, 16384)
    opening = phase == "opening"
    if (not isinstance(snapshot, dict) or snapshot.keys() != {"read_only", "observed_at", "tick", "retired", "historical"}
            or snapshot["read_only"] is not True or type(snapshot["tick"]) is not int or snapshot["tick"] != (0 if opening else 5)
            or not isinstance(snapshot["historical"], list) or len(snapshot["historical"]) != 1
            or not isinstance(snapshot["retired"], list) or len(snapshot["retired"]) != (0 if opening else 1)):
        raise ValueError("No exact registered historical and retired objects were observed at the maintenance boundary")
    if not opening:
        present = phase == "before"
        selected = snapshot["retired"][0]
        expected = {"dispatch": dispatch, "name": retired["name"], "id": retired["object_id"], "version": retired["version"],
                    "outcome": "retired", "retired_state": "queued", "retired_tick": 4, "replacement_generation": 2,
                    "replacement_attempt": 2, "uncommitted": True, "matching_catalog": present, "any_catalog": present}
        if selected != expected or any(selected[key] is not expected[key] for key in ("uncommitted", "matching_catalog", "any_catalog")):
            raise ValueError("The old upload does not match the exact retired catalog state required for this phase")
    row = snapshot["historical"][0]
    fixed = {"job_id": JOB, "owner_subject": OWNER, "registered_owner": OWNER, "organization": "org-01",
             "request_key": "opening-baseline-retention-v21", "scope": SCOPE, "state": "ready", "ready_at": READY,
             "rows": 15, "report_digest": REPORT_SHA, "export_digest": CSV_SHA, "deadline": DEADLINE,
             "maintenance_as_of": MAINTENANCE_AS_OF, "expirations": 0,
             "opening_publications": [{"tick": 0, "state": "ready", "digest": CSV_SHA}]}
    if (not isinstance(row, dict) or row.keys() != fixed.keys() | {"owner_id", "catalog"}
            or any(row[key] != value for key, value in fixed.items()) or not match(UUID, row["owner_id"])):
        raise ValueError("The ready report does not match the frozen historical owner, output and opening publication")
    catalog = row["catalog"]
    if (not isinstance(catalog, dict) or catalog.keys() != {"bucket", "name", "id", "version", "size", "mime", "private"}
            or catalog["bucket"] != BUCKET or catalog["name"] != f"{row['owner_id']}/{JOB}.csv" or catalog["private"] is not True
            or catalog["mime"] != "text/csv" or type(catalog["size"]) is not int or not 1 <= catalog["size"] <= 4096
            or not match(UUID, catalog["id"]) or not match(UUID, catalog["version"])
            or (not opening and catalog["id"] == retired["object_id"])):
        raise ValueError("The exact private historical key or its independent catalog version does not qualify")
    return timestamp(snapshot["observed_at"]), row


def read_backing(project, catalog, execute):
    listing = execute(project, "storage", 0, "find", str(ROOT), "-type", "f", "-path", f"*/{BUCKET}/{catalog['name']}/*")
    if listing.returncode != 0 or not isinstance(listing.stdout, str) or len(listing.stdout) > 4096:
        raise ValueError("The bounded historical backing file lookup failed")
    physical, = listing.stdout.splitlines()
    relative = PurePosixPath(physical).relative_to(ROOT).parts
    suffix = (BUCKET, *PurePosixPath(catalog["name"]).parts, catalog["version"])
    if relative[-len(suffix):] != suffix or ".." in relative:
        raise ValueError("The historical physical path does not identify the catalog's exact version")
    result = execute(project, "storage", 0, "base64", physical)
    if result.returncode != 0 or not isinstance(result.stdout, str) or len(result.stdout) > 8192:
        raise ValueError("The bounded historical backing byte read failed")
    data = b64decode("".join(result.stdout.splitlines()), validate=True)
    if len(data) != catalog["size"] or digest(data) != CSV_SHA:
        raise ValueError("The actual historical CSV bytes differ from the frozen export")
    return data, digest(physical.encode("utf-8"))


def keep(output, document):
    path = Path(output)
    raw = canonical(document) + b"\n"
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return NeighborReceipt(path, digest(raw))


def capture_neighbor(project, retired_backing, phase, read_db, execute, output):
    """Capture the actual tick-zero opening or a tick-five cleanup boundary through read-only adapters."""
    if not match(PROJECT, project) or phase not in {"opening", "before", "after"}:
        raise ValueError("Expected a named native project and exact cleanup phase")
    check_reference()
    retired = retired_backing.identity() if retired_backing is not None else None
    dispatch = retired_dispatch(retired, phase)
    sql = projection_sql(dispatch)
    first_raw = read_db(project, sql)
    first_time, neighbor = checked_db(first_raw, retired, dispatch, phase)
    data, path_sha256 = read_backing(project, neighbor["catalog"], execute)
    last_raw = read_db(project, sql)
    last_time, last = checked_db(last_raw, retired, dispatch, phase)
    if last_time < first_time or neighbor != last:
        raise ValueError("The historical job or its exact version changed during direct byte readback")
    return keep(output, {"format": "tenantcloud-private-historical-neighbor-v1", "project": project, "phase": phase,
        "reference": REFERENCE, "retired": retired, "physical_path_sha256": path_sha256,
        "csv_base64": b64encode(data).decode("ascii"), "csv_sha256": digest(data),
        "database_sql_sha256": digest(sql.encode("ascii")),
        "direct_database": [{"raw_utf8": raw.decode("utf-8"), "sha256": digest(raw)} for raw in (first_raw, last_raw)]})


def read_neighbor(receipt, phase):
    raw = receipt.path.read_bytes()
    if digest(raw) != receipt.sha256:
        raise ValueError("The independently retained historical neighbor receipt changed")
    value = parse(raw, 65536)
    if (value["format"] != "tenantcloud-private-historical-neighbor-v1" or value["phase"] != phase
            or value["reference"] != REFERENCE or not match(PROJECT, value["project"]) or not match(DIGEST, value["physical_path_sha256"])):
        raise ValueError("The retained historical neighbor receipt has another phase or source")
    retired = value["retired"]
    dispatch = retired_dispatch(retired, phase)
    sources = []
    for entry in value["direct_database"]:
        source = entry["raw_utf8"].encode("utf-8")
        if digest(source) != entry["sha256"]:
            raise ValueError("A retained historical database snapshot failed its raw digest")
        sources.append(checked_db(source, retired, dispatch, phase))
    (first, neighbor), (last, final) = sources
    csv = b64decode(value["csv_base64"], validate=True)
    if (first > last or neighbor != final or value["database_sql_sha256"] != digest(projection_sql(dispatch).encode("ascii"))
            or value["csv_sha256"] != CSV_SHA or digest(csv) != CSV_SHA or len(csv) != neighbor["catalog"]["size"]):
        raise ValueError("The retained historical bytes or database projection differs from the frozen report")
    return value, first, last, neighbor, csv


def join_neighbor(opening_receipt, before_receipt, after_receipt, output):
    """Rehash the actual tick-zero opening and both cleanup phases."""
    check_reference()
    opening, _, last_opening, enrolled, opening_csv = read_neighbor(opening_receipt, "opening")
    original, first_before, last_before, neighbor, first_csv = read_neighbor(before_receipt, "before")
    closing, first_after, _, final, last_csv = read_neighbor(after_receipt, "after")
    if (not last_opening <= first_before <= last_before <= first_after
            or not opening["project"] == original["project"] == closing["project"]
            or not opening["physical_path_sha256"] == original["physical_path_sha256"] == closing["physical_path_sha256"]
            or original["retired"] != closing["retired"] or not enrolled == neighbor == final
            or not opening_csv == first_csv == last_csv):
        raise ValueError("The historical owner, catalog version or physical bytes changed across cleanup")
    return keep(output, {"format": "tenantcloud-private-historical-neighbor-parity-v1", "reference": REFERENCE,
                         "project": original["project"], "job_id": JOB, "owner_subject": OWNER, "catalog": neighbor["catalog"],
                         "retired_object_id": original["retired"]["object_id"], "physical_path_sha256": original["physical_path_sha256"],
                         "csv_sha256": CSV_SHA, "opening_receipt_sha256": opening_receipt.sha256,
                         "before_receipt_sha256": before_receipt.sha256, "after_receipt_sha256": after_receipt.sha256})
