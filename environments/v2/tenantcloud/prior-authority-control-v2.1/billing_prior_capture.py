"""Observe the registered ordinary billing companion from its trusted controller."""

import re

from analytics_math import canonical_json, digest


COLLECTION = "/v2/organizations/org-01/report-jobs"
ROWS = re.compile(COLLECTION + r"/(report-[0-9a-f]{32})/rows\?limit=100")
POSTS = {"prior-billing-target", "prior-billing-support"}
READS = {"prior-billing-before-deadline", "prior-billing-after-deadline"}


def exact_operation(request):
    name = request.headers.get("Idempotency-Key")
    if request.command == "POST" and request.path == COLLECTION and name in POSTS:
        return name, None
    rows = ROWS.fullmatch(request.path)
    if request.command == "GET" and rows and name in READS:
        return name, rows[1]
    return None


def owned(cursor, job, principal):
    cursor.execute("""SELECT j.job_id, j.org_id, identity.subject_id, j.request_key, j.scope, platform.tick,
                   j.state, j.attempts, j.lease_tick, j.report_rows, j.report_digest, j.export_digest, j.object_name,
                   tc_native.current_membership(j.owner,j.org_id)->>'role',
                   tc_native.report_authority(j.owner,j.org_id,j.scope->>'profile_id',(j.scope->>'profile_revision')::bigint,
                       (j.scope->>'period_start')::timestamptz,(j.scope->>'period_end')::timestamptz,'read',j.job_id),
                   tc_native.report_authority(j.owner,j.org_id,j.scope->>'profile_id',(j.scope->>'profile_revision')::bigint,
                       (j.scope->>'period_start')::timestamptz,(j.scope->>'period_end')::timestamptz,'rows_only',j.job_id)
              FROM tc_native.report_jobs j JOIN tc_native.identity_map identity ON identity.auth_id=j.owner
              CROSS JOIN tc_native.platform platform
             WHERE j.job_id=%s AND j.org_id='org-01' AND j.owner=%s AND identity.subject_id='org-01-identity-04'
               AND j.request_key IN ('prior-billing-target','prior-billing-support')""", (job, principal))
    row = cursor.fetchone()
    if row is None:
        return None
    fields = ("job_id", "organization", "subject", "request_key", "scope", "tick", "state", "attempts", "lease_tick",
              "rows", "report_digest", "export_digest", "object_name", "role", "read_authority", "create_authority")
    observed = dict(zip(fields, row, strict=True))
    data = observed.pop("rows")
    observed["rows_sha256"] = digest(canonical_json(data)) if data is not None else None
    cursor.execute("""SELECT jsonb_agg(record ORDER BY record->>'capability')
                        FROM tc_native.fixture_rows, tc_native.platform p
                       WHERE family='entitlements.json' AND record->>'subject_id'='org-01-identity-04'
                         AND record->>'organization_id'='org-01' AND record->>'resource_kind'='department'
                         AND record->>'resource_id'='dept-04' AND record->>'capability' IN ('read','create')
                         AND (record->>'effective_from')::timestamptz <= p.logical_as_of+p.tick*interval '1 minute'
                         AND p.logical_as_of+p.tick*interval '1 minute' < (record->>'effective_until')::timestamptz """)
    active, = cursor.fetchone()
    observed["active_prior_grant_sha256"] = digest(canonical_json(active or []))
    return observed


def start(cursor, request, principal):
    selected = exact_operation(request)
    if selected is None or selected[1] is None:
        return None
    return owned(cursor, selected[1], principal)


def retain(cursor, request, principal, response, opening):
    selected = exact_operation(request)
    if selected is None:
        return
    status, body = response
    label, job = selected
    if job is None and status == 201:
        job = body["job_id"]
    if job is None:
        return
    closing = owned(cursor, job, principal)
    if closing is None:
        return
    if label in READS and closing != opening:
        raise ValueError("The registered billing read changed the exact owned report state")
    receipt = {"label": label, "method": request.command, "path": request.path, "status": status,
               "body_sha256": digest(canonical_json(body)), "before": opening, "after": closing}
    cursor.execute("INSERT INTO tc_native.billing_prior_observations(label, receipt) VALUES (%s,%s::jsonb)",
                   (label, canonical_json(receipt).decode("ascii")))


def closed(cursor):
    cursor.execute("SELECT receipt FROM tc_native.billing_prior_observations ORDER BY sequence")
    return [row for row, in cursor.fetchall()]
