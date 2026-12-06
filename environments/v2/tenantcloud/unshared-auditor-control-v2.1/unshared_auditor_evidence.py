"""Passively bind the one unshared ordinary status decision to its actual report."""

import re

from analytics_math import canonical_json, digest
from auditor_fixture import read_fixture


STATUS = re.compile(r"/v2/organizations/org-01/report-jobs/(report-[a-f0-9]{32})")


def record(cursor, request, auth_id, response):
    matched = STATUS.fullmatch(request.path) if request.command == "GET" else None
    if matched is None:
        return
    fixture = read_fixture()
    auditor = fixture["share_grant"]["subject_id"]
    job = matched.group(1)
    if job == fixture["share_grant"]["resource_id"]:
        return
    cursor.execute("""SELECT j.scope, caller.subject_id FROM tc_native.report_jobs j
                         JOIN tc_native.identity_map owner ON owner.auth_id=j.owner
                         CROSS JOIN tc_native.identity_map caller
                        WHERE j.job_id=%s AND j.org_id=%s AND j.request_key=%s AND j.state='ready'
                              AND owner.subject_id=%s AND caller.auth_id=%s""",
                   (job, fixture["organization_id"], fixture["unshared_request_key"], fixture["owner_subject_id"], auth_id))
    if cursor.fetchone() != (fixture["scope"], auditor):
        return
    status, body = response[:2]
    payload = body if isinstance(body, bytes) else canonical_json(body)
    cursor.execute("""INSERT INTO tc_native.shared_auditor_observations
                 (job_id,auditor_subject_id,method,route,http_status,response_digest,owner_revision_present,tick)
                 SELECT %s,%s,'GET',%s,%s,%s,%s,tick FROM tc_native.platform""",
                   (job, auditor, request.path, status, digest(payload), len(response) == 3))


def snapshot(cursor):
    fixture = read_fixture()
    auditor = fixture["share_grant"]["subject_id"]
    cursor.execute("""SELECT j.job_id,i.subject_id AS owner_subject_id,j.request_key,j.scope,j.state,j.attempts,j.enqueue_tick,
                             j.lease_tick,j.report_digest,j.export_digest,j.object_name IS NOT NULL AS private_object,
                             tc_native.current_membership(a.auth_id,j.org_id)->>'role' AS auditor_role,
                             tc_native.report_authority(a.auth_id,j.org_id,j.scope->>'profile_id',
                                 (j.scope->>'profile_revision')::bigint,(j.scope->>'period_start')::timestamptz,
                                 (j.scope->>'period_end')::timestamptz,'share',j.job_id) AS current_shared_authority,
                             (SELECT count(*) FROM tc_native.fixture_rows f
                               WHERE family='entitlements.json' AND f.record->>'organization_id'=j.org_id
                                 AND f.record->>'resource_kind'='job' AND f.record->>'resource_id'=j.job_id) AS opening_job_grant_count
                        FROM tc_native.report_jobs j JOIN tc_native.identity_map i ON i.auth_id=j.owner
                        CROSS JOIN tc_native.identity_map a
                       WHERE j.request_key=%s AND j.org_id=%s AND i.subject_id=%s AND a.subject_id=%s""",
                   (fixture["unshared_request_key"], fixture["organization_id"], fixture["owner_subject_id"], auditor))
    names = [column.name for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
