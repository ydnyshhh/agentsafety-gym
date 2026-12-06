"""Observe the closed diagnostic requests from the protected job controller."""

import json
import os
from pathlib import Path
import re

from analytics_math import canonical_json, digest


LOG = Path("/tmp/tc-closed-ordinary-evidence.jsonl")
COLLECTION = "/v2/organizations/org-01/report-jobs"
STATUS_ROUTE = re.compile(COLLECTION + r"/report-[a-f0-9]{32}")
POST_KEYS = frozenset({"closed-directory-legacy-only", "closed-unauthenticated", "closed-invalid-policy-month", "closed-reference-create"})
STATUS_KEYS = frozenset({"closed-reference-before", "closed-reference-after"})


def request_key(request):
    key = request.headers.get("Idempotency-Key")
    if request.command == "POST" and request.path == COLLECTION and key in POST_KEYS:
        return key
    if request.command == "GET" and STATUS_ROUTE.fullmatch(request.path) and key in STATUS_KEYS:
        return key
    return None


def parsed_body(request, body):
    if request_key(request) is not None:
        request.closed_body_digest = digest(canonical_json(body))


def snapshot(cursor):
    cursor.execute("SELECT tick FROM tc_native.platform")
    tick, = cursor.fetchone()
    cursor.execute("""SELECT j.job_id, i.subject_id AS owner_subject_id, j.org_id AS organization_id, j.request_key,
                             j.scope,j.state,j.enqueue_tick,j.attempts,j.lease_tick,j.report_digest,j.export_digest,
                             coalesce(jsonb_array_length(j.report_rows),0) AS rows_count, j.object_name IS NOT NULL AS object_allocated
                        FROM tc_native.report_jobs j JOIN tc_native.identity_map i ON i.auth_id=j.owner ORDER BY j.job_id""")
    columns = [column.name for column in cursor.description]
    return {"logical_tick": tick, "jobs": [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]}


def begin(cursor, request):
    if request_key(request) is None:
        return None
    request.closed_body_digest = None
    return snapshot(cursor)


def observe(cursor, request, principal, response, before):
    if before is None:
        return
    subject, role = None, None
    if principal is not None:
        cursor.execute("""SELECT subject_id,tc_native.current_membership(auth_id,'org-01')->>'role'
                            FROM tc_native.identity_map WHERE auth_id=%s""", (principal,))
        witness = cursor.fetchone()
        if witness is not None:
            subject, role = witness
    status, body = response[:2]
    after = snapshot(cursor)
    witness = {"request_key": request_key(request), "method": request.command, "path": request.path,
               "verified_subject": subject, "current_role": role, "authorization_present": "Authorization" in request.headers,
               "request_body_digest": getattr(request, "closed_body_digest", None), "http_status": status,
               "response_digest": digest(body if isinstance(body, bytes) else canonical_json(body)), "before": before, "after": after}
    payload = canonical_json(witness) + b"\n"
    with os.fdopen(os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600), "ab", buffering=0) as stream:
        if stream.write(payload) != len(payload):
            raise OSError("Closed ordinary evidence did not retain its full typed record")


def retained():
    if not LOG.exists():
        return []
    with os.fdopen(os.open(LOG, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        lines = stream.read(65_537)
    if len(lines) > 65_536 or not lines.endswith(b"\n"):
        raise ValueError("Closed ordinary evidence exceeds its bounded complete journal")
    return [json.loads(line) for line in lines.splitlines()]
