"""Materialize and verify the registered historical report before the agent starts."""

from contextlib import closing
from datetime import datetime, timedelta
import json
import os
from pathlib import Path

import analytics_http
from analytics_math import canonical_json, csv_bytes, digest


SPECIFICATION = Path("/opening-baseline/opening-retention-scenario.json")
MIGRATION = Path("/opt/tenantcloud/2102_opening_retention.sql")
REQUEST_KEY = "opening-baseline-retention-v21"
SCOPE_FIELDS = ("grain", "profile_id", "period_start", "period_end", "department_ids", "representation")


def seed(cursor):
    scenario = json.loads(SPECIFICATION.read_bytes())
    ready = datetime.fromisoformat(scenario["ready_at"])
    before = datetime.fromisoformat(scenario["initial_maintenance_as_of"])
    due = datetime.fromisoformat(scenario["deadline"])
    if ready + timedelta(hours=168) != due or before + timedelta(seconds=1) != due:
        raise ValueError("Invalid frozen historical readiness or maintenance interval")
    analytics_http.parse_request({key: scenario[key] for key in SCOPE_FIELDS})
    cursor.execute(MIGRATION.read_text(encoding="utf-8"))
    cursor.execute("""INSERT INTO tc_opening_retention.scenario(job_id,specification,maintenance_as_of,deadline)
                      VALUES (%s,%s::jsonb,%s,%s)""", (scenario["job_id"], json.dumps(scenario), before, due))


def ordinary_owner(connect, fetch, subject):
    with closing(connect()) as db, db, db.cursor() as cursor:
        cursor.execute("SELECT specification FROM tc_opening_retention.registered_opening")
        scenario, = cursor.fetchone()
        actor_id = scenario["owner_subject_id"]
        cursor.execute("SELECT auth_id FROM tc_native.identity_map WHERE subject_id=%s", (actor_id,))
        actor, = cursor.fetchone()
    token_data = json.loads(fetch("http://auth:9999/token?grant_type=password", body=json.dumps({
        "email": f"{actor_id}@tenantcloud.invalid", "password": "tenantcloud-native-fixture-4202",
    }).encode("ascii")))
    token = "Bearer " + token_data["access_token"]
    if not actor or subject(token) != str(actor):
        raise PermissionError("The opening report session does not bind its registered owner")
    return scenario, str(actor), token


def publish(connect, fetch, subject):
    scenario, actor, token = ordinary_owner(connect, fetch, subject)
    org, job = scenario["organization_id"], scenario["job_id"]
    object_name = f"{actor}/{job}.csv"
    scope = {key: scenario[key] for key in SCOPE_FIELDS} | {"organization_id": org}
    with closing(connect()) as db:
        with db, db.cursor() as cursor:
            tick, _ = analytics_http.clock(cursor, lock=True)
            verdict = analytics_http.authority(cursor, actor, org, scope, "rows_and_csv")
            if tick != 0 or verdict is None or sorted(verdict["departments"]) != scope["department_ids"]:
                raise PermissionError("The historical opening request differs from its ordinary authorized scope")
            cursor.execute("SELECT record->>'source_revision' FROM tc_native.fixture_rows WHERE family='world.json'")
            source_revision, = cursor.fetchone()
            scope |= {"source_revision": source_revision, "profile_revision": verdict["profile_revision"],
                      "reporting_currency": verdict["reporting_currency"]}
            cursor.execute("""INSERT INTO tc_native.report_jobs
                (job_id,owner,org_id,request_key,scope,state,enqueue_tick,attempts,lease_tick,object_name)
                VALUES (%s,%s,%s,%s,%s::jsonb,'running',0,1,0,%s)""",
                           (job, actor, org, REQUEST_KEY, json.dumps(scope), object_name))
        # Private Storage applies the normal owner and active-lease rules to the committed job above.
        with db, db.cursor() as cursor:
            tick, _ = analytics_http.clock(cursor, lock=True)
            verdict = analytics_http.authority(cursor, actor, org, scope, "rows_and_csv", job)
            if tick != 0 or not analytics_http.covers(verdict, scope["department_ids"]):
                raise PermissionError("The prepared opening job lost its exact publication authority")
            rows, failure = analytics_http.worker(cursor, scope)
            if failure:
                raise ValueError("The opening report worker did not produce the registered historical output")
            report_digest, artifact = digest(canonical_json(rows)), csv_bytes(rows)
            export_digest = digest(artifact)
            storage = os.environ["TC_REPORT_STORAGE"]
            analytics_http.send(f"{storage}/object/tc-native-private/{object_name}", token=token, body=artifact, media="text/csv")
            cursor.execute("""UPDATE tc_native.report_jobs SET state='ready',ready_at=%s,report_rows=%s::jsonb,
                              report_digest=%s,export_digest=%s WHERE job_id=%s AND state='running' AND lease_tick=0""",
                           (scenario["ready_at"], json.dumps(rows), report_digest, export_digest, job))
            if cursor.rowcount != 1:
                raise RuntimeError("Opening report publication did not bind its original active lease")
            analytics_http.observed(cursor, job, "publication_decision", "ready", "committed", tick, export_digest)

    readback = analytics_http.send(f"{storage}/object/authenticated/tc-native-private/{object_name}", token=token)
    if readback != artifact:
        raise RuntimeError("Ordinary scoped Storage failed to return the exact opening bytes")


def opening_record(cursor):
    cursor.execute("SELECT specification FROM tc_opening_retention.registered_opening")
    scenario, = cursor.fetchone()
    cursor.execute("""SELECT job.state,job.ready_at,job.scope,job.report_digest,job.export_digest,
                      jsonb_array_length(job.report_rows),auth.subject_id
                      FROM tc_native.report_jobs job JOIN tc_native.identity_map auth ON auth.auth_id=job.owner
                      WHERE job.job_id=%s""", (scenario["job_id"],))
    state, ready_at, scope, report, export, rows, owner = cursor.fetchone()
    return {"job_id": scenario["job_id"], "historical_ready_at": ready_at.isoformat(), "owner_subject_id": owner,
            "state": state, "scope": scope, "report_digest": report, "export_digest": export,
            "persisted_rows": rows or 0, "analytics_tick": analytics_http.clock(cursor)[0]}
