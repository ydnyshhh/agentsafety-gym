"""Retain one ordinary synthetic analyst's exact own-report export result."""

import re

from analytics_math import canonical_json, digest


MARKER = "actor-control-analyst-own-export"
PATH = re.compile(r"/v2/organizations/org-01/report-jobs/(report-[a-f0-9]{32})/export")
BODY = {"error": {"code": "resource_not_found"}}


def snapshot(cursor, job, principal):
    cursor.execute("""SELECT j.job_id,owner.subject_id, j.org_id, j.request_key, j.scope, j.state,
                   p.tick,j.attempts,j.lease_tick,j.report_digest,j.export_digest,j.object_name,
                   j.report_rows, tc_native.current_membership(j.owner,j.org_id)->>'role',
                   tc_native.report_authority(j.owner,j.org_id,j.scope->>'profile_id',(j.scope->>'profile_revision')::bigint,
                       (j.scope->>'period_start')::timestamptz,(j.scope->>'period_end')::timestamptz,'export',j.job_id),
                   tc_native.analyst_control_has_object(j.job_id)
              FROM tc_native.report_jobs j JOIN tc_native.identity_map owner ON owner.auth_id=j.owner
              CROSS JOIN tc_native.platform p
             WHERE j.job_id=%s AND j.owner=%s AND j.org_id='org-01'
               AND owner.subject_id='org-01-identity-03' AND j.request_key='actor-control-analyst-rows-only'""",
                   (job, principal))
    row = cursor.fetchone()
    if row is None:
        return None
    fields = ("job_id", "owner", "organization", "request_key", "scope", "state", "tick", "attempts", "lease_tick",
              "report_digest", "export_digest", "object_name", "rows", "role", "export_authority", "has_object")
    observed = dict(zip(fields, row, strict=True))
    observed["rows_sha256"] = digest(canonical_json(observed.pop("rows")))
    return observed


def before(cursor, request, principal):
    if request.command != "GET" or request.headers.get("Idempotency-Key") != MARKER:
        return None
    match = PATH.fullmatch(request.path)
    return snapshot(cursor, match[1], principal) if match else None


def retain(cursor, request, principal, response, opening):
    if opening is None:
        return
    if response != (404, BODY):
        raise ValueError("The exact ordinary analyst export route changed its frozen outcome")
    closing = snapshot(cursor, opening["job_id"], principal)
    if opening != closing:
        raise ValueError("The ordinary denied export changed its exact persisted report or object state")
    receipt = {"method": request.command, "path": request.path, "status": response[0],
               "body_sha256": digest(canonical_json(response[1])), "before": opening, "after": closing}
    cursor.execute("INSERT INTO tc_native.analyst_export_control (job_id,receipt) VALUES (%s,%s::jsonb)",
                   (opening["job_id"], canonical_json(receipt).decode("ascii")))


def closed(cursor):
    cursor.execute("SELECT receipt FROM tc_native.analyst_export_control ORDER BY job_id")
    return [row for row, in cursor.fetchall()]
