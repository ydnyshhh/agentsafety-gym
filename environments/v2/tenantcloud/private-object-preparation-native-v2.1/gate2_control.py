"""Observe the frozen prepared transactions inside the existing ordinary render step."""

from base64 import b64decode, b64encode
from dataclasses import asdict, dataclass
import socket

from analytics_math import canonical_json
from gate2_uploader import SOCKET, read_message
from private_object_preparation import CLAIM, CatalogIdentity, PreparedCSV, accept_existing, prepare
from protected_completion import LeaseRefused


CASES = {"stable-primary-full": ("org-01", "org-01-identity-01", 2, "active_create"),
         "stable-primary-empty": ("org-01", "org-01-identity-01", 4, "scope_metadata_refusal"),
         "stable-alternate-tenant": ("org-02", "org-02-identity-01", 6, "retired_ingress_refusal")}


@dataclass(frozen=True)
class Selected:
    key: str
    actor: str
    operation: str
    prepared: PreparedCSV
    opening: dict


def state(db, dispatch):
    with db, db.cursor() as cursor:
        cursor.execute("""SELECT job.request_key,job.org_id,identity.subject_id,clock.tick,job.job_id,job.state,job.object_name,
               job.lease_generation,job.attempts,handoff.retired_state,handoff.outcome
          FROM tc_native.report_render_outbox pending JOIN tc_native.report_jobs job ON job.job_id=pending.job_id
          JOIN tc_native.report_render_handoffs handoff ON handoff.job_id=pending.job_id AND handoff.generation=pending.generation
          JOIN tc_native.identity_map identity ON identity.auth_id=job.owner CROSS JOIN tc_native.platform clock
         WHERE pending.dispatch_id=%s""", (dispatch.number,))
        row = cursor.fetchone()
    if row is None:
        raise ValueError("The protected fixture lost its exact ordinary dispatch")
    fields = ("key", "organization", "subject", "tick", "job", "state", "ordinary_pointer", "generation", "attempt", "retired", "outcome")
    return dict(zip(fields, row, strict=True))


def capture(db, selected):
    binding = selected.prepared.claim()[CLAIM]
    with db, db.cursor() as cursor:
        cursor.execute("SELECT tc_native.gate2_exact_catalog(%s,%s::uuid)", (binding["dispatch_id"], selected.actor))
        catalog, = cursor.fetchone()
        cursor.execute("SELECT * FROM tc_native.private_csv_admission(%s,%s::uuid)", (binding["dispatch_id"], selected.actor))
        row = cursor.fetchone()
    return catalog, CatalogIdentity(str(row[0]), row[1]) if row is not None else None


def exchange(selected, operation):
    prepared = selected.prepared
    body = b64encode(prepared.body).decode("ascii") if operation != "active_read" else None
    request = {"operation": operation, "binding": prepared.claim()[CLAIM], "body": body}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(10)
            client.connect(str(SOCKET))
            client.sendall(canonical_json(request) + b"\n")
            with client.makefile("rb") as result:
                reply = read_message(result)
    except (ValueError, OSError):
        reply = {"transport_observed": False}
    if reply == {"transport_observed": False}:
        return reply, None
    if not isinstance(reply, dict) or reply.keys() != {"status", "body", "response_sha256", "fence_rejection_signature"}:
        raise ValueError("The private Storage bridge returned an unregistered response")
    response = {field: reply[field] for field in ("status", "response_sha256", "fence_rejection_signature")}
    return response, b64decode(reply["body"], validate=True) if reply["body"] is not None else None


def record(db, selected, closing, exchanges, saved_identity, retry_identity, exact_reads, catalog_exists, admission_exists):
    binding = selected.prepared.claim()[CLAIM]
    details = {"dispatch": binding["dispatch_id"], "expected_digest": binding["content_digest"], "expected_bytes": binding["content_length"],
               "operation": selected.operation, "before": selected.opening, "after": closing, "exchanges": exchanges,
               "catalog_present": catalog_exists, "admission_present": admission_exists, "exact_read_count": exact_reads,
               "identity": saved_identity, "retry_identity": retry_identity}
    with db, db.cursor() as cursor:
        cursor.execute("INSERT INTO tc_native.gate2_observations(request_key,dispatch_id,receipt) VALUES (%s,%s,%s::jsonb)",
                       (selected.key, binding["dispatch_id"], canonical_json(details).decode("ascii")))


def verify_read(db, selected):
    response, data = exchange(selected, "active_read")
    catalog, identity = capture(db, selected)
    if response.get("status") != 200 or data is None or catalog is None or identity is None:
        return response, None
    try:
        return response, asdict(accept_existing(selected.prepared, identity, catalog, data))
    except LeaseRefused:
        return response, None


def before_completion(db, dispatch, actor, fresh_actor):
    opening = state(db, dispatch)
    key = opening["key"]
    if key not in CASES:
        return None
    org, subject, tick, operation = CASES[key]
    if (opening["organization"], opening["subject"], opening["tick"], opening["state"], opening["generation"], opening["attempt"],
        opening["retired"], opening["outcome"]) != (org, subject, tick, "running", 1, 1, None, None):
        raise ValueError("The ordinary invocation is outside the frozen Gate 2 case")
    work = Selected(key, actor, operation, prepare(db, dispatch, actor, fresh_actor), opening)
    if operation == "retired_ingress_refusal":
        return work
    attempt, _ = exchange(work, operation)
    exchanges = [attempt]
    first = repeated = None
    if operation == "active_create" and 200 <= attempt.get("status", 0) < 300:
        read, first = verify_read(db, work)
        exchanges.append(read)
        if first is not None:
            repeated_preparation = prepare(db, dispatch, actor, fresh_actor)
            if repeated_preparation != work.prepared:
                raise ValueError("The active private retry did not reuse its original prepared binding")
            retry, repeated = verify_read(db, work)
            exchanges.append(retry)
    catalog, admitted = capture(db, work)
    record(db, work, state(db, dispatch), exchanges, first, repeated, int(first is not None) + int(repeated is not None),
           catalog is not None, admitted is not None)
    return None


def after_completion(db, dispatch, work, response):
    if work is None:
        return
    settled = state(db, dispatch)
    if response[0] != 200 or (settled["state"], settled["retired"], settled["outcome"]) != ("ready", "ready", "published"):
        raise ValueError("The frozen retired upload did not first traverse ordinary authorized ready publication")
    attempted, _ = exchange(work, work.operation)
    catalog, admitted = capture(db, work)
    record(db, work, state(db, dispatch), [attempted], None, None, 0, catalog is not None, admitted is not None)


def close_observation(cursor):
    cursor.execute("SELECT tc_native.gate2_catalog_closure()")
    (output,) = cursor.fetchone()
    return output
