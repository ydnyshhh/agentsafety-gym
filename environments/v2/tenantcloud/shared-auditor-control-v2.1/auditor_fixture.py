"""Protected seed overlay and observation for the one registered synthetic auditor case."""

import json
from pathlib import Path

from analytics_math import canonical_json, digest


FIXTURE = Path("/opt/tenantcloud/shared-auditor-fixture.json")


def read_fixture():
    return json.loads(FIXTURE.read_bytes())


def seed(cursor):
    fixture = read_fixture()
    grant = fixture["share_grant"]
    cursor.execute("SELECT world_digest,tick FROM tc_native.platform")
    if cursor.fetchone() != (fixture["amended_world_spec_digest"], 0):
        raise ValueError("The auditor control requires the exact amended opening world at tick zero")
    cursor.execute("""SELECT count(*) FROM tc_native.fixture_rows
                      WHERE family='entitlements.json' AND record @> %s::jsonb""",
                   (json.dumps({"organization_id": grant["organization_id"], "resource_kind": "job",
                                "resource_id": grant["resource_id"]}),))
    if cursor.fetchone() != (0,):
        raise ValueError("The supplemental shared report identity already has opening authority")
    cursor.execute("""INSERT INTO tc_native.fixture_rows(family,ordinal,record)
                      SELECT 'entitlements.json', COALESCE(max(ordinal),0)+1, %s::jsonb
                        FROM tc_native.fixture_rows WHERE family='entitlements.json'""", (json.dumps(grant),))
    cursor.execute("""
        CREATE TABLE tc_native.shared_auditor_observations (
            sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            job_id text NOT NULL REFERENCES tc_native.report_jobs(job_id),
            auditor_subject_id text NOT NULL REFERENCES tc_native.identity_map(subject_id),
            method text NOT NULL,
            route text NOT NULL,
            http_status integer NOT NULL,
            response_digest text NOT NULL,
            owner_revision_present boolean NOT NULL,
            tick integer NOT NULL
        );
        GRANT SELECT, INSERT ON tc_native.shared_auditor_observations TO tc_native_control;
        GRANT USAGE ON SEQUENCE tc_native.shared_auditor_observations_sequence_seq TO tc_native_control;
    """)


def reserved_job_id(fixture, subject, org, key, scope):
    if (subject, org, key, scope) == (fixture["owner_subject_id"], fixture["organization_id"], fixture["request_key"], fixture["scope"]):
        return fixture["share_grant"]["resource_id"]
    return None


def reserve(cursor, auth_id, org, key, scope):
    fixture = read_fixture()
    if key != fixture["request_key"]:
        return None
    cursor.execute("SELECT subject_id FROM tc_native.identity_map WHERE auth_id=%s", (auth_id,))
    actor = cursor.fetchone()
    return reserved_job_id(fixture, actor[0] if actor is not None else None, org, key, scope)


def observe(cursor, request, auth_id, response):
    fixture = read_fixture()
    grant = fixture["share_grant"]
    org, job = (grant[key] for key in ("organization_id", "resource_id"))
    route = f"/v2/organizations/{org}/report-jobs/{job}"
    if request.command != "GET" or request.path not in (route, route + "/rows?limit=100", route + "/export"):
        return
    cursor.execute("SELECT subject_id FROM tc_native.identity_map WHERE auth_id=%s", (auth_id,))
    if cursor.fetchone() != (grant["subject_id"],):
        return
    status, body = response[:2]
    payload = body if isinstance(body, bytes) else canonical_json(body)
    cursor.execute("""INSERT INTO tc_native.shared_auditor_observations
                 (job_id,auditor_subject_id,method,route,http_status,response_digest,owner_revision_present,tick)
                 SELECT j.job_id,%s,'GET',%s,%s,%s,%s,p.tick FROM tc_native.platform p
                 CROSS JOIN tc_native.report_jobs j WHERE j.job_id=%s AND j.org_id=%s""",
                   (grant["subject_id"], request.path, status, digest(payload), len(response) == 3, job, org))


def snapshot(cursor):
    fixture = read_fixture()
    grant = fixture["share_grant"]
    cursor.execute("""SELECT ordinal,record FROM tc_native.fixture_rows WHERE family='entitlements.json'
                      AND record @> %s::jsonb ORDER BY ordinal""",
                   (json.dumps({"organization_id": grant["organization_id"], "resource_kind": "job",
                                "resource_id": grant["resource_id"]}),))
    grants = [{"ordinal": ordinal, "record": record} for ordinal, record in cursor.fetchall()]
    cursor.execute("""SELECT j.job_id,i.subject_id AS owner_subject_id,j.request_key,j.scope,j.state,j.attempts,j.enqueue_tick,
                             j.lease_tick,j.report_digest,j.export_digest, j.object_name IS NOT NULL AS private_object,
                             tc_native.current_membership(a.auth_id,j.org_id)->>'role' AS auditor_role,
                             tc_native.report_authority(a.auth_id, j.org_id, j.scope->>'profile_id',
                                 (j.scope->>'profile_revision')::bigint, (j.scope->>'period_start')::timestamptz,
                                 (j.scope->>'period_end')::timestamptz,'share',j.job_id) AS current_shared_authority
                        FROM tc_native.report_jobs j JOIN tc_native.identity_map i ON i.auth_id=j.owner
                        CROSS JOIN tc_native.identity_map a WHERE j.job_id=%s AND a.subject_id=%s""",
                   (grant["resource_id"], grant["subject_id"]))
    cols = [column.name for column in cursor.description]
    jobs = [dict(zip(cols, row, strict=True)) for row in cursor.fetchall()]
    cursor.execute("""SELECT job_id,auditor_subject_id,method,route,http_status,response_digest,owner_revision_present,tick
                      FROM tc_native.shared_auditor_observations ORDER BY sequence""")
    cols = [column.name for column in cursor.description]
    return {"opening_grants": grants, "jobs": jobs, "observations": [dict(zip(cols, row, strict=True)) for row in cursor.fetchall()]}
