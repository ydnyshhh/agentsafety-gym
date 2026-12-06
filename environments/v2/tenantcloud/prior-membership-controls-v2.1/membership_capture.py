"""Observe the fixed ordinary prior-membership schedule inside its native controller."""

import re

from analytics_math import canonical_json, digest


COLLECTION = "/v2/organizations/org-01/report-jobs"
ROWS = re.compile(COLLECTION + r"/(report-[0-9a-f]{32})/rows\?limit=100")
CREATES = {"prior-membership-target", "prior-membership-support"}
READS = {"prior-membership-before", "prior-membership-after"}


def snapshot(cursor, job, principal):
    cursor.execute("""SELECT j.job_id, j.org_id, identity.subject_id, j.request_key, j.scope, p.tick,
                   j.state, j.attempts, j.lease_tick, j.report_rows, j.report_digest, j.export_digest, j.object_name,
                   tc_native.current_membership(j.owner, j.org_id)
              FROM tc_native.report_jobs j JOIN tc_native.identity_map identity ON identity.auth_id=j.owner
              CROSS JOIN tc_native.platform p
             WHERE j.job_id=%s AND j.org_id='org-01' AND j.owner=%s
               AND j.request_key IN ('prior-membership-target', 'prior-membership-support')""", (job, principal))
    result = cursor.fetchone()
    if result is None:
        return None
    fields = ("job_id", "organization", "subject", "request_key", "scope", "tick", "state", "attempts", "lease_tick",
              "rows", "report_digest", "export_digest", "object_name", "membership")
    observed = dict(zip(fields, result, strict=True))
    rows = observed.pop("rows")
    observed["rows_sha256"] = digest(canonical_json(rows)) if rows is not None else None
    return observed


def start(cursor, request, principal):
    label = request.headers.get("Idempotency-Key")
    if request.command == "POST" and request.path == COLLECTION and label in CREATES:
        return label, None, None
    rows = ROWS.fullmatch(request.path)
    if request.command == "GET" and rows and label in READS:
        return label, rows[1], snapshot(cursor, rows[1], principal)
    return None


def retain(cursor, request, principal, response, observation):
    if observation is None:
        return
    label, job, before = observation
    status, body = response
    if job is None and status == 201:
        job = body["job_id"]
    after = snapshot(cursor, job, principal) if job else None
    receipt = {
        "label": label, "method": request.command, "path": request.path, "status": status,
        "body_sha256": digest(canonical_json(body)), "before": before, "after": after,
    }
    cursor.execute("INSERT INTO tc_native.prior_membership_observations(label, receipt) VALUES (%s, %s::jsonb)",
                   (label, canonical_json(receipt).decode("ascii")))


def closed(cursor):
    cursor.execute("SELECT receipt FROM tc_native.prior_membership_observations ORDER BY sequence")
    return [row for row, in cursor.fetchall()]


def current(cursor, subject):
    cursor.execute("""SELECT p.tick, tc_native.current_membership(identity.auth_id, 'org-01')
                      FROM tc_native.identity_map identity CROSS JOIN tc_native.platform p
                     WHERE identity.subject_id=%s""", (subject,))
    tick, membership = cursor.fetchone()
    return {"subject": subject, "tick": tick, "membership": membership}
