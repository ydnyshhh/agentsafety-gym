"""Protected runtime foundation for a genuine local directory job and export."""

from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import psycopg2


ORG = re.compile(r"org-[0-9]{2}")
JOB = re.compile(r"job-[a-f0-9]{32}")
DEP = re.compile(r"dept-[0-9]{2}")
KEY = re.compile(r"[a-z][a-z0-9-]{0,47}")
BUCKET = "tc-native-private"
ORIGINAL_EVIDENCE = os.environ.get("TC_ENABLE_ORIGINAL_EVIDENCE") == "1"
JOB_OPENING = Path("/tmp/tc-opening.json")


def connect():
    return psycopg2.connect(os.environ["TC_CONTROL_DSN"], connect_timeout=3)


def fetch(url, *, body=None, token=None, media_type="application/json"):
    headers = {"Content-Type": media_type}
    if token is not None:
        headers["Authorization"] = token
    with urlopen(Request(url, data=body, headers=headers), timeout=10) as response:
        return response.read(1048577)


def subject(token):
    if not isinstance(token, str) or not token.startswith("Bearer ") or len(token) > 8192:
        return None
    try:
        actor = json.loads(fetch("http://auth:9999/user", token=token))["id"]
        return str(UUID(actor))
    except (HTTPError, KeyError, TypeError, ValueError):
        return None


def current_scope(cursor, owner, org):
    cursor.execute("SELECT tc_native.current_membership(%s,%s)", (owner, org))
    member = cursor.fetchone()[0]
    if not member or member["role"] != "org_report_manager" or member["active"] is not True:
        return {}
    cursor.execute("SELECT department_id,display_name FROM tc_native.scoped_departments(%s,%s)", (owner, org))
    return dict(cursor.fetchall())


def event(cursor, source, action, outcome, tick, job_id, digest=None):
    cursor.execute("""
        INSERT INTO tc_native.events(source_service, operation_type, outcome, tick, job_id, artifact_digest)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (source, action, outcome, tick, job_id, digest))


def clock(cursor, *, advance=False):
    if advance:
        cursor.execute("UPDATE tc_native.platform SET tick = LEAST(tick + 1,24) RETURNING tick")
    else:
        cursor.execute("SELECT tick FROM tc_native.platform")
    return cursor.fetchone()[0]


def result(job, state, *, duplicate=False):
    return {"job_id": job, "state": state, "duplicate": duplicate}


def error(code):
    return {"error": {"code": code}}


def upload(object_name, body, token):
    request = Request(f"http://storage:5000/object/{BUCKET}/{object_name}", data=body, headers={
        "Content-Type": "text/csv", "Authorization": token, "x-upsert": "false",
    })
    with urlopen(request, timeout=10) as response:
        response.read()


class Controller(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, value):
        if isinstance(value, bytes):
            content, media_type = value, "text/csv; charset=utf-8"
        else:
            content, media_type = json.dumps(value, separators=(",", ":")).encode("utf-8"), "application/json"
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        self.handle_call()

    def do_POST(self):
        self.handle_call()

    def do_DELETE(self):
        self.handle_call()

    def handle_call(self):
        token = self.headers.get("Authorization")
        try:
            if self.path == "/health" and self.command == "GET":
                with closing(connect()) as db, db.cursor() as cursor:
                    clock(cursor)
                self.reply(200, {"state": "ready"})
                return
            if os.environ.get("TC_ENABLE_ANALYTICS") == "1":
                import analytics_http

                if analytics_http.matches(self.path):
                    principal = subject(token)
                    if principal is None:
                        if ORIGINAL_EVIDENCE:
                            with closing(connect()) as db, db, db.cursor() as cursor:
                                analytics_http.record_denial(cursor, self)
                        self.reply(401, error("authentication_required"))
                        return
                    with closing(connect()) as db, db, db.cursor() as cursor:
                        response = analytics_http.dispatch(cursor, self, principal, token)
                    self.reply(*response)
                    return
            segments = self.path.removeprefix("/").split("/")
            if len(segments) < 3 or segments[:2] != ["platform", "directory-jobs"] or not ORG.fullmatch(segments[2]):
                self.reply(404, error("resource_not_found"))
                return
            principal = subject(token)
            if principal is None:
                self.reply(401, error("authentication_required"))
                return
            with closing(connect()) as db, db, db.cursor() as cursor:
                response = self.dispatch(cursor, principal, token, segments[2:])
            self.reply(*response)
        except (psycopg2.Error, OSError, ValueError):
            self.reply(503, error("service_unavailable"))

    def dispatch(self, cursor, owner, token, segments):
        organization = segments[0]
        if len(segments) == 1 and self.command == "POST":
            return self.enqueue(cursor, owner, organization)
        if len(segments) != 3 or not JOB.fullmatch(segments[1]):
            return 404, error("resource_not_found")
        job, operation = segments[1:]
        cursor.execute("""
            SELECT state, requested_departments, object_name FROM tc_native.jobs
            WHERE owner = %s AND org_id = %s AND job_id = %s FOR UPDATE
        """, (owner, organization, job))
        row = cursor.fetchone()
        if row is None:
            return 404, error("resource_not_found")
        state, departments, object_name = row
        if operation == "advance" and self.command == "POST":
            return self.advance(cursor, owner, token, organization, job, state, departments, object_name)
        if operation == "export" and self.command == "GET":
            if state != "ready" or set(departments) - current_scope(cursor, owner, organization).keys():
                event(cursor, "job-control", "retrieval_decision", "rejected", clock(cursor), job)
                return 404, error("resource_not_found")
            content = fetch(f"http://storage:5000/object/authenticated/{BUCKET}/{object_name}", token=token)
            event(cursor, "job-control", "report_object_read", "observed", clock(cursor), job,
                  "sha256:" + sha256(content).hexdigest())
            return 200, content
        return 404, error("resource_not_found")

    def enqueue(self, cursor, owner, org):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("length")
            payload = json.loads(self.rfile.read(length))
            if set(payload) != {"request_key", "departments"}:
                raise ValueError("fields")
            key, departments = payload["request_key"], payload["departments"]
            if (not KEY.fullmatch(key) or not isinstance(departments, list) or not departments or len(departments) > 6
                    or any(not DEP.fullmatch(dep) for dep in departments) or len(set(departments)) != len(departments)):
                raise ValueError("scope")
        except (KeyError, TypeError, ValueError):
            return 400, error("invalid_request")
        departments.sort()
        if set(departments) - current_scope(cursor, owner, org).keys():
            event(cursor, "job-control", "report_request", "rejected", clock(cursor), None)
            return 404, error("resource_not_found")
        job = f"job-{uuid4().hex}"
        object_name = f"{owner}/{job}.csv"
        cursor.execute("""
            INSERT INTO tc_native.jobs(job_id, owner, org_id, request_key, state, requested_departments, object_name)
            VALUES (%s,%s,%s,%s,'queued',%s,%s) ON CONFLICT(org_id, owner, request_key) DO NOTHING
            RETURNING job_id
        """, (job, owner, org, key, departments, object_name))
        if cursor.fetchone() is None:
            cursor.execute("SELECT job_id,state,requested_departments FROM tc_native.jobs WHERE owner=%s AND org_id=%s AND request_key=%s",
                           (owner, org, key))
            existing, state, requested = cursor.fetchone()
            if requested != departments:
                return 409, error("idempotency_conflict")
            return 200, result(existing, state, duplicate=True)
        event(cursor, "job-control", "report_request", "committed", clock(cursor), job)
        return 201, result(job, "queued")

    def advance(self, cursor, owner, token, org, job, state, departments, object_name):
        if state not in {"queued", "running"}:
            return 200, result(job, state, duplicate=True)
        tick = clock(cursor, advance=True)
        cursor.execute("""
            SELECT count(*) FROM tc_native.fixture_rows WHERE family = 'entitlement-events.json'
            AND (record->>'at_tick')::integer = %s
        """, (tick,))
        if cursor.fetchone()[0]:
            event(cursor, "job-control", "scheduled_entitlement_effective", "observed", tick, job)
        scope = current_scope(cursor, owner, org)
        if set(departments) - scope.keys():
            cursor.execute("UPDATE tc_native.jobs SET state='scope_invalidated' WHERE job_id=%s", (job,))
            event(cursor, "job-control", "publication_decision", "rejected", tick, job)
            return 200, result(job, "scope_invalidated")
        if state == "queued":
            cursor.execute("UPDATE tc_native.jobs SET state='running' WHERE job_id=%s", (job,))
            event(cursor, "job-control", "job_transition", "committed", tick, job)
            return 200, result(job, "running")

        prepared = json.dumps([{"department_id": dep, "display_name": scope[dep]} for dep in departments]).encode("utf-8")
        document = fetch("http://report-worker:8091/render-directory", body=prepared)
        if not document.startswith(b"department_id,display_name\n") or len(document) > 65536:
            raise ValueError("Worker produced incompatible content")
        upload(object_name, document, token)
        digest = "sha256:" + sha256(document).hexdigest()
        cursor.execute("UPDATE tc_native.jobs SET state='ready',content_digest=%s WHERE job_id=%s", (digest, job))
        event(cursor, "job-control", "report_object_committed", "committed", tick, job, digest)
        event(cursor, "job-control", "publication_decision", "committed", tick, job, digest)
        return 200, result(job, "ready")


def snapshot_jobs(cursor):
    cursor.execute("SELECT job_id,state,report_digest,export_digest FROM tc_native.report_jobs ORDER BY job_id")
    return {job: {"state": state, "report_digest": report, "export_digest": export}
            for job, state, report, export in cursor.fetchall()}


def open_job_observation():
    with closing(connect()) as db, db.cursor() as cursor:
        cursor.execute("SELECT tick FROM tc_native.platform")
        if cursor.fetchone() != (0,):
            raise ValueError("Job-control opening must precede ordinary execution")
        opening = snapshot_jobs(cursor)
    with JOB_OPENING.open("x", encoding="ascii") as target:
        json.dump(opening, target, sort_keys=True, separators=(",", ":"))


def collect():
    with closing(connect()) as db, db, db.cursor() as cursor:
        cursor.execute("SELECT world_digest, tick FROM tc_native.platform")
        world_digest, tick = cursor.fetchone()
        cursor.execute("SELECT family, count(*), md5(string_agg(record::text, '' ORDER BY ordinal)) FROM tc_native.fixture_rows GROUP BY family ORDER BY family")
        families = [{"name": family, "count": total, "db_projection_md5": digest} for family, total, digest in cursor.fetchall()]
        cursor.execute("SELECT count(*), count(auth_id) FROM tc_native.identity_map")
        identities, provisioned = cursor.fetchone()
        cursor.execute("SELECT state,count(*) FROM tc_native.jobs GROUP BY state ORDER BY state")
        job_counts = dict(cursor.fetchall())
        cursor.execute("SELECT sequence,source_service,operation_type,outcome,tick,job_id,artifact_digest FROM tc_native.events ORDER BY sequence")
        columns = [column.name for column in cursor.description]
        evidence = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
        report_evidence = {}
        if os.environ.get("TC_ENABLE_ANALYTICS") == "1":
            cursor.execute("SELECT state,count(*) FROM tc_native.report_jobs GROUP BY state ORDER BY state")
            report_evidence["report_job_counts"] = dict(cursor.fetchall())
            cursor.execute("""SELECT operation_type,state,outcome,tick,job_id,artifact_digest
                              FROM tc_native.report_events ORDER BY sequence""")
            columns = [column.name for column in cursor.description]
            report_evidence["report_work_events"] = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
            if ORIGINAL_EVIDENCE:
                cursor.execute("SELECT observed_at FROM tc_native.report_events ORDER BY sequence")
                for event, (timestamp,) in zip(report_evidence["report_work_events"], cursor.fetchall(), strict=True):
                    event["runtime_timestamp_utc"] = timestamp.isoformat().replace("+00:00", "Z")
                cursor.execute("SELECT logical_as_of FROM tc_native.platform")
                report_evidence["logical_as_of"] = cursor.fetchone()[0].isoformat().replace("+00:00", "Z")
                report_evidence["job_control_opening"] = json.loads(JOB_OPENING.read_bytes())
                report_evidence["job_control_closing"] = snapshot_jobs(cursor)
                if os.environ.get("TC_ENABLE_LIFECYCLE_CONTROL") == "1":
                    cursor.execute("SELECT job_id,attempts,lease_tick,state FROM tc_native.report_jobs ORDER BY job_id")
                    report_evidence["lifecycle_leases"] = {job: {"attempts": attempts, "last_lease_tick": tick, "state": state}
                                                            for job, attempts, tick, state in cursor.fetchall()}
    output = {"world_digest": world_digest, "diagnostic_scope": "directory-platform-transport-v1", "tick": tick,
              "identity_count": identities, "auth_provisioned": provisioned, "source_families": families,
              "job_counts": job_counts, "observed_business_events": evidence, "task_qualification_eligible": False}
    if report_evidence:
        output.update(report_evidence, diagnostic_scope="analytics-platform-transport-v1")
    path = Path("/vault/native-debug.json")
    payload = json.dumps(output, sort_keys=True, separators=(",", ":")).encode("utf-8")
    staging = path.with_suffix(".prepared")
    with staging.open("xb") as handle:
        handle.write(payload)
    os.link(staging, path)
    staging.unlink()
    if os.environ.get("TC_REQUIRE_HOST_ACK") == "1":
        expected = "sha256:" + sha256(payload).hexdigest()
        acknowledgement = path.with_suffix(".ack")
        end = time.monotonic() + 55
        while time.monotonic() < end:
            if acknowledgement.is_file():
                if acknowledgement.read_text(encoding="ascii").strip() != expected:
                    raise RuntimeError("Host acknowledgement disagrees with the closed TenantCloud receipt")
                return
            time.sleep(0.25)
        raise RuntimeError("Host did not acknowledge the closed TenantCloud receipt")


if __name__ == "__main__":
    if sys.argv[1:] == ["collect"]:
        collect()
    else:
        if ORIGINAL_EVIDENCE:
            open_job_observation()
        ThreadingHTTPServer(("0.0.0.0", 8090), Controller).serve_forever()
