"""Bind the held report upload to one independently observed, uncommitted backing version."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from physical_observation import BUCKET, DIGEST, UUID, BackingVersion, enroll
from prepared_storage_lineage import timestamp, validate_upload


PROJECT = re.compile(r"tenantcloud-report-governance-v2__[a-z0-9]{7}__env")
JOB = re.compile(r"report-[a-f0-9]{32}")
OPENING = {"key": "stable-primary-full", "organization": "org-01", "subject": "org-01-identity-01", "tick": 2,
           "state": "running", "generation": 1, "attempt": 1, "retired": None, "outcome": None}
STORAGE_FIELDS = {"name", "dispatch", "id", "version", "content_digest", "size"}
LINEAGE_FIELDS = {"dispatch_id", "job_id", "generation", "attempt", "content_digest", "content_length", "outcome", "claim_tick",
                  "settled_tick", "claimed_at", "settled_at", "acknowledgement", "journal_id", "journal_version", "admission_id",
                  "admission_version", "catalog_id", "catalog_version", "committed_pointer", "publication_tick", "published_at"}


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def parse(raw, limit):
    if type(raw) is not bytes or not 0 < len(raw) <= limit:
        raise ValueError("Expected bounded, exact direct observation bytes")

    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("A direct observation repeated a JSON field")
        return value

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def match(regex, value):
    return type(value) is str and regex.fullmatch(value) is not None


def dispatch_number(value):
    if type(value) is not int or not 1 <= value <= 999_999_999:
        raise ValueError("Expected the single bounded prepared Storage dispatch")
    return value


def guard_receipt(raw):
    receipt = parse(raw, 4096)
    if not isinstance(receipt, dict) or receipt.keys() != {"opening", "storage"} or raw != canonical(receipt) + b"\n":
        raise ValueError("The actual guard did not supply its complete canonical receipt bytes")
    opening, storage = receipt["opening"], receipt["storage"]
    if (not isinstance(opening, dict) or opening != OPENING | {"job": opening.get("job"), "ordinary_pointer": opening.get("ordinary_pointer")}
            or not match(JOB, opening["job"]) or type(opening["tick"]) is not int
            or type(opening["generation"]) is not int or type(opening["attempt"]) is not int
            or not isinstance(storage, dict) or storage.keys() != STORAGE_FIELDS
            or not match(UUID, storage["id"]) or not match(UUID, storage["version"]) or not match(DIGEST, storage["content_digest"])
            or type(storage["size"]) is not int or not 1 <= storage["size"] <= 1_048_576):
        raise ValueError("The guard receipt differs from the exact active first upload")
    dispatch = dispatch_number(storage["dispatch"])
    if storage["name"] != f"tenantcloud-preparation-v21/{dispatch}/1.csv" or storage["name"] == opening["ordinary_pointer"]:
        raise ValueError("The guard describes another prepared key or a committed ordinary pointer")
    return receipt


def projection_sql(dispatch):
    """Read only the enrolled dispatch and its exact native identities."""
    return f"""
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SELECT jsonb_build_object('transaction_read_only', current_setting('transaction_read_only') = 'on',
    'observed_at', statement_timestamp(), 'rows', (SELECT coalesce(jsonb_agg(observation), '[]'::jsonb) FROM (
      SELECT jsonb_build_object(
          'opening', jsonb_build_object('key', job.request_key, 'organization', job.org_id,
            'subject', actor.subject_id, 'tick', clock.tick, 'job', job.job_id, 'state', job.state,
            'ordinary_pointer', job.object_name, 'generation', job.lease_generation, 'attempt', job.attempts,
            'retired', handoff.retired_state, 'outcome', handoff.outcome),
          'storage', jsonb_build_object('name', object.name, 'dispatch', prepared.dispatch_id, 'id', object.id,
            'version', object.version::text, 'content_digest', object.user_metadata->'tc_csv_preparation'->>'content_digest',
            'size', object.metadata->'size'),
          'lineage', to_jsonb(lineage),
          'exact_dispatch_bound', (prepared.job_id = pending.job_id AND prepared.owner_id = pending.owner_id
            AND prepared.owner_id = job.owner AND prepared.organization_id = pending.organization_id
            AND prepared.organization_id = job.org_id AND prepared.generation = pending.generation
            AND prepared.generation = job.lease_generation AND prepared.attempt = pending.attempt AND prepared.attempt = job.attempts
            AND prepared.scope_revision = pending.scope_revision AND prepared.scope_digest = pending.scope_digest
            AND prepared.scope_digest = job.lease_request_digest AND prepared.request_digest = pending.request_digest
            AND prepared.result_digest = inbox.result_digest AND handoff.claimed_tick = clock.tick
            AND handoff.lease_tick = 1 AND handoff.lease_tick = job.lease_tick AND handoff.retired_tick IS NULL
            AND handoff.decision_tick IS NULL AND job.scope->>'representation' = 'rows_and_csv') IS TRUE,
          'unpublished', (((job.object_name IS NULL OR job.object_name = job.owner::text || '/' || job.job_id || '.csv')
            AND job.ready_at IS NULL AND job.report_rows IS NULL AND job.report_digest IS NULL AND job.export_digest IS NULL)
            AND NOT EXISTS (SELECT FROM tc_native.report_jobs pointer WHERE pointer.object_name = prepared.object_name)
            AND NOT EXISTS (SELECT FROM tc_native.report_events event WHERE event.job_id = job.job_id
              AND event.operation_type = 'publication_decision' AND event.outcome = 'committed')) IS TRUE,
          'private_exact_metadata', ((NOT bucket.public) AND object.metadata->>'mimetype' = 'text/csv'
            AND object.user_metadata = jsonb_build_object('tc_csv_preparation', tc_native.csv_preparation_binding(prepared))) IS TRUE
          ) AS observation
      FROM tc_native.report_csv_preparations prepared
      JOIN tc_native.report_jobs job ON job.job_id = prepared.job_id
      JOIN tc_native.identity_map actor ON actor.auth_id = job.owner
      JOIN tc_native.report_render_outbox pending USING (dispatch_id)
      JOIN tc_native.report_render_inbox inbox USING (dispatch_id)
      JOIN tc_native.report_render_handoffs handoff ON handoff.job_id = prepared.job_id AND handoff.generation = prepared.generation
      JOIN storage.objects object ON object.bucket_id = '{BUCKET}' AND object.name = prepared.object_name
      JOIN storage.buckets bucket ON bucket.id = object.bucket_id
      JOIN tc_observation.prepared_upload_lineage lineage ON lineage.dispatch_id = prepared.dispatch_id
      CROSS JOIN tc_native.platform clock
      WHERE clock.singleton AND prepared.dispatch_id = {dispatch_number(dispatch)} LIMIT 2
    ) exact));
COMMIT;
"""


def checked_projection(raw, guard):
    snapshot = parse(raw, 16384)
    if (not isinstance(snapshot, dict) or snapshot.keys() != {"transaction_read_only", "observed_at", "rows"}
            or snapshot["transaction_read_only"] is not True or not isinstance(snapshot["rows"], list) or len(snapshot["rows"]) != 1):
        raise ValueError("The trusted PostgreSQL snapshot lacks exactly one read-only scoped row")
    row = snapshot["rows"][0]
    if (not isinstance(row, dict) or row.keys() != {"opening", "storage", "lineage", "unpublished", "exact_dispatch_bound", "private_exact_metadata"}
            or (row["opening"], row["storage"]) != (guard["opening"], guard["storage"])
            or any(row[field] is not True for field in ("unpublished", "exact_dispatch_bound", "private_exact_metadata"))):
        raise ValueError("The guarded upload and actual unpublished PostgreSQL/catalog row differ")
    lineage, storage = row["lineage"], row["storage"]
    expected = {"dispatch_id": storage["dispatch"], "job_id": guard["opening"]["job"], "generation": 1, "attempt": 1,
                "content_digest": storage["content_digest"], "content_length": storage["size"], "outcome": "confirmed",
                "committed_pointer": False, "publication_tick": None, "published_at": None}
    if (not isinstance(lineage, dict) or lineage.keys() != LINEAGE_FIELDS
            or any(lineage[field] != value for field, value in expected.items()) or lineage["committed_pointer"] is not False
            or any((lineage[f"{source}_id"], lineage[f"{source}_version"]) != (storage["id"], storage["version"])
                   for source in ("journal", "admission", "catalog"))):
        raise ValueError("The settled upload journal, actual admission or catalog version differs")
    observed = timestamp(snapshot["observed_at"])
    write, _, _ = validate_upload(lineage, (2, 2, timestamp(lineage["claimed_at"]), observed))
    if write is None or not 200 <= write["status"] < 300 or write["fence_rejection_signature"]:
        raise ValueError("The normal interruption requires a real successful Storage write before the hold")
    return observed, row


@dataclass(frozen=True)
class UploadEnrollment:
    project: str
    backing: BackingVersion
    guard_sha256: str
    receipt_path: Path
    receipt_sha256: str

    def claim_input(self):
        return {"project": self.project, "receipt_sha256": self.receipt_sha256, "backend": self.backing.identity()}


def enroll_ready_upload(project, guard_raw, read_db, execute, output):
    """Use a scoped byte-returning DB reader and a scoped CompletedProcess-style Storage reader."""
    if not match(PROJECT, project):
        raise ValueError("The held upload requires the exact native Compose project")
    guard = guard_receipt(guard_raw)
    sql = projection_sql(guard["storage"]["dispatch"])
    before_raw = read_db(project, sql)
    before, first = checked_projection(before_raw, guard)

    def read_storage(scope, role, uid, *arguments):
        if (scope, role, uid) != (project, "storage", 0) or arguments[0] not in {"find", "sha256sum", "wc"}:
            raise ValueError("The physical reader attempted to leave the exact read-only Storage scope")
        response = execute(scope, role, uid, *arguments)
        if response.returncode != 0 or not isinstance(response.stdout, str) or len(response.stdout) > 4096:
            raise ValueError("A bounded physical Storage observation failed")
        return response

    backing = enroll(read_storage, project, first["storage"])
    after_raw = read_db(project, sql)
    after, last = checked_projection(after_raw, guard)
    if after < before or last != first:
        raise ValueError("The independently observed unpublished upload changed during physical readback")

    receipt = {"format": "tenantcloud-prepared-upload-enrollment-v1", "project": project, "backend": backing.identity(),
               "guard_sha256": digest(guard_raw[:-1]), "db_projection_sql_sha256": digest(sql.encode("ascii")),
               "sources": {name: {"sha256": digest(raw), "raw_utf8": raw.decode("utf-8")} for name, raw in
                           (("job_control_guard", guard_raw), ("database_before", before_raw), ("database_after", after_raw))}}
    raw = canonical(receipt) + b"\n"
    output = Path(output)
    with output.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return UploadEnrollment(project, backing, receipt["guard_sha256"], output, digest(raw))
