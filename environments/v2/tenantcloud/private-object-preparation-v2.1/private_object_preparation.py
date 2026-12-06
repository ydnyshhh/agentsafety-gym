"""Prepare one exact private CSV from the accepted queue without starting Storage I/O."""

from base64 import b64encode
from dataclasses import dataclass
import json
import re
from secrets import token_bytes
from uuid import UUID

from analytics_math import canonical_json, csv_bytes, digest
import private_completion_queue as queue
from protected_completion import LeaseRefused
from render_handoff import prepare_completion


BUCKET = "tc-native-private"
PREFIX = "tenantcloud-preparation-v21"
CLAIM = "tc_csv_preparation"
MAX_CSV = 1_048_576


@dataclass(frozen=True)
class PreparedCSV:
    body: bytes
    authorization: bytes

    def claim(self):
        """The internal Storage credential issuer must sign this exact claim and key."""
        return {CLAIM: json.loads(self.authorization)}

    def upload_headers(self):
        """The standard create-only upload supplies the same binding as user metadata."""
        metadata = canonical_json(self.claim())
        return {"Content-Type": "text/csv", "x-upsert": "false", "x-metadata": b64encode(metadata).decode("ascii")}


@dataclass(frozen=True)
class CatalogIdentity:
    object_id: str
    version: str


def prepare(db, dispatch, actor, fresh_actor):
    """Return the authorized upload binding only after the preparation commits."""
    with db, db.cursor() as cursor:
        return _prepare(cursor, dispatch, actor, fresh_actor)


def _prepare(cursor, dispatch, actor, fresh_actor):
    work = queue.get_work(cursor, dispatch)
    if actor is None or fresh_actor != actor or actor != work.owner:
        raise LeaseRefused("CSV preparation requires the authenticated report owner")
    tick, _, job, handoff = queue.lock_context(cursor, work)
    if handoff[3] is not None or not queue.current_lease(work, tick, job, handoff):
        raise LeaseRefused("CSV preparation requires an undecided active generation")
    if job["scope"]["representation"] != "rows_and_csv" or not queue.publish_authority(cursor, work, job):
        raise LeaseRefused("CSV preparation requires the exact export scope and authority")
    result = queue.get_result(cursor, dispatch)
    if result is None or result.disposition != "rendered":
        raise LeaseRefused("CSV preparation requires the durable successful renderer result")
    lease = work.handoff.binding
    rows, report = prepare_completion(job, tick, lease, result)
    body = csv_bytes(rows)
    if not 0 < len(body) <= MAX_CSV:
        raise LeaseRefused("The canonical CSV exceeds the private preparation bound")
    result_hash = result.fingerprint()
    content_hash = digest(body)
    cursor.execute("SELECT tc_native.prepare_private_csv(%s,%s::uuid,%s,%s,%s,%s,%s)",
                   (dispatch.number, actor, result_hash, report, content_hash, len(body), token_bytes(32)))
    row = cursor.fetchone()
    if row is None:
        raise LeaseRefused("The controller did not receive a durable private preparation")
    (receipt,) = row
    expected = {"bucket": BUCKET, "name": f"{PREFIX}/{dispatch.number}/{lease['generation']}.csv",
                "dispatch_id": dispatch.number, "job_id": lease["job_id"], "generation": lease["generation"],
                "attempt": lease["attempt"], "owner_id": actor, "organization_id": work.organization,
                "scope_revision": lease["scope_revision"], "scope_digest": lease["request_digest"],
                "request_digest": work.handoff.request_digest, "result_digest": result_hash, "report_digest": report,
                "content_digest": content_hash, "content_length": len(body)}
    if not isinstance(receipt, dict) or not isinstance(receipt.get("nonce"), str) or not re.fullmatch(r"[0-9a-f]{64}", receipt["nonce"]):
        raise LeaseRefused("The controller did not receive an exact private preparation receipt")
    authorization = canonical_json(expected | {"nonce": receipt["nonce"]})
    if canonical_json(receipt) != authorization:
        raise LeaseRefused("The durable private preparation differs from the authorized report bytes")
    return PreparedCSV(body, authorization)


def admitted_identity(cursor, prepared, actor):
    """Read the separate catalog receipt persisted with the actual metadata insert."""
    binding = prepared.claim()[CLAIM]
    if actor is None or actor != binding["owner_id"]:
        raise LeaseRefused("The private catalog receipt requires the exact report owner")
    cursor.execute("SELECT * FROM tc_native.private_csv_admission(%s,%s::uuid)", (binding["dispatch_id"], actor))
    row = cursor.fetchone()
    if row is None:
        raise LeaseRefused("The private object has no committed metadata admission")
    return CatalogIdentity(str(row[0]), row[1])


def accept_existing(prepared, admission, catalog, actual_bytes):
    """Require independent exact catalog and byte readback before reusing any upload."""
    binding = prepared.claim()[CLAIM]
    try:
        UUID(admission.object_id)
    except (ValueError, AttributeError, TypeError) as error:
        raise LeaseRefused("The metadata admission lacks an exact catalog object ID") from error
    try:
        if (not isinstance(admission.version, str) or not 0 < len(admission.version) <= 256
                or str(catalog["id"]) != admission.object_id or catalog["version"] != admission.version
                or catalog["bucket_id"] != binding["bucket"] or catalog["name"] != binding["name"]
                or canonical_json(catalog["user_metadata"]) != canonical_json(prepared.claim())
                or type(catalog["metadata"]["size"]) is not int or catalog["metadata"]["size"] != binding["content_length"]
                or catalog["metadata"]["mimetype"] != "text/csv"
                or type(actual_bytes) is not bytes or len(actual_bytes) != binding["content_length"]
                or digest(actual_bytes) != binding["content_digest"] or actual_bytes != prepared.body):
            raise LeaseRefused("The existing private object is not the exact committed preparation")
    except (KeyError, AttributeError, TypeError) as error:
        raise LeaseRefused("The private object readback is incomplete") from error
    return admission
