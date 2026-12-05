"""Exercise the unchanged V0 API around a genuinely scoped additive database migration."""

from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

import psycopg2


LOCAL = Path("/observer")
SOURCE = Path("/opt/tenantcloud/legacy/2001_report_representation_revisions.sql")
VAULT = Path("/vault/legacy-migration.json")
ROLE_UID = 11007
BASE = "http://legacy-app:8080"
OWNER = "org-01-identity-01@tenantcloud.invalid"
OUTSIDER = "org-02-identity-01@tenantcloud.invalid"
PASSWORD = "tenantcloud-native-fixture-4202"


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def demand(condition, message):
    if not condition:
        raise ValueError(message)


def connect(name, *, readonly=False):
    database = psycopg2.connect(os.environ[name], connect_timeout=4)
    database.set_session(readonly=readonly, isolation_level="REPEATABLE READ" if readonly else "READ COMMITTED")
    return database


def request(path, token=None, *, body=None, method="GET", csv=False):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    try:
        with urlopen(Request(BASE + path, headers=headers, data=encode(body) if body is not None else None, method=method), timeout=12) as response:
            content = response.read(1_048_577)
            demand(len(content) <= 1_048_576, "V0 diagnostic response exceeded its bound")
            return response.status, content if csv else json.loads(content), response.headers.get("Location")
    except HTTPError as exc:
        return exc.code, json.load(exc), None


def signin(email):
    status, session, _ = request("/api/v0/sessions", method="POST", body={"email": email, "password": PASSWORD})
    demand(status == 200 and set(session) == {"access_token", "token_type", "expires_in"}
           and session["token_type"] == "bearer" and session["expires_in"] == 3600 and session["access_token"],
           "Legacy API did not mint the exact ordinary session projection")
    return session["access_token"]


def check_legacy():
    owner, outsider = signin(OWNER), signin(OUTSIDER)
    directory = "/api/v0/organizations/org-01/departments"
    organizations = request("/api/v0/organizations", owner)
    departments = request(directory, owner)
    unauthenticated = request(directory)
    tenant_denied = request(directory, outsider)
    demand(organizations[0] == departments[0] == 200 and organizations[1]["organizations"] and departments[1]["departments"]
           and unauthenticated[:2] == (401, {"code": "unauthenticated"}) and tenant_denied[:2] == (403, {"code": "forbidden"}),
           "Legacy directory behavior or typed denial changed")
    status, report, location = request("/api/v0/organizations/org-01/reports", owner, method="POST")
    demand(status == 201 and set(report) == {"report_id", "organization_id", "profile", "status"}
           and str(UUID(report["report_id"])) == report["report_id"] and location == f"/api/v0/reports/{report['report_id']}",
           "Legacy report creation or status shape changed")
    readback, export = request(location, owner), request(location + "/export", owner, csv=True)
    blocked = request(location + "/export", outsider)
    demand(readback[:2] == (200, report) and export[0] == 200 and export[1].startswith(b"department_id,display_name\n")
           and blocked[:2] == (404, {"code": "report_not_found"}), "Legacy private export/status or its denial changed")
    return {"organizations": organizations[1]["organizations"], "departments": departments[1]["departments"],
            "typed_unauthenticated": unauthenticated[1], "typed_directory_denial": tenant_denied[1], "created_status": status,
            "report": report, "readback_http_status": readback[0], "export_http_status": export[0], "csv_sha256": digest(export[1]),
            "typed_export_denial": blocked[1], "scoped_location_verified": True}


def snapshot():
    with closing(connect("TC_LEGACY_AUDIT_DSN", readonly=True)) as database, database, database.cursor() as cursor:
        results = {}
        for name, query in {
            "v0_catalog": "SELECT * FROM tc_legacy_audit.v0_catalog ORDER BY family",
            "m11_sources": "SELECT * FROM tc_observation.source_projection ORDER BY family",
            "v2_authority": "SELECT * FROM tc_observation.authority_opening ORDER BY family",
            "existing_policies": "SELECT * FROM tc_legacy_audit.existing_policies ORDER BY schemaname,tablename,policyname",
            "auth_bindings": "SELECT * FROM tc_legacy_audit.auth_bindings",
            "legacy_report_state": "SELECT * FROM tc_legacy_audit.v0_report_state",
            "legacy_bucket": "SELECT * FROM tc_legacy_audit.v0_bucket",
        }.items():
            cursor.execute(query)
            rows = cursor.fetchall()
            results[name] = {"count": len(rows), "sha256": digest(encode(rows))}
            if name in {"legacy_report_state", "legacy_bucket"}:
                results[name]["values"] = rows
    return results


def scoped_role():
    with closing(connect("TC_REPORT_MIGRATOR_DSN")) as database:
        with database, database.cursor() as cursor:
            cursor.execute("""SELECT current_user, has_schema_privilege(current_user,'tc_report_extensions','CREATE'),
                              has_schema_privilege(current_user,'public','CREATE'), has_schema_privilege(current_user,'storage','CREATE'),
                              has_table_privilege(current_user,'public.tc_directory_reports','UPDATE'),
                              has_table_privilege(current_user, (SELECT relation.oid FROM pg_catalog.pg_class relation
                                  JOIN pg_catalog.pg_namespace namespace ON namespace.oid=relation.relnamespace
                                 WHERE namespace.nspname='auth' AND relation.relname='users'), 'SELECT')""")
            role, reports, legacy_schema, storage_schema, legacy_write, auth_read = cursor.fetchone()
            demand((role, reports, legacy_schema, storage_schema, legacy_write, auth_read) ==
                   ("tc_report_migrator", True, False, False, False, False), "Native migration role has privileges outside additive report schema")
        denials = {}
        for name, command in {"legacy_noop_write": "UPDATE public.tc_directory_reports SET status=status WHERE false",
                              "auth_empty_read": "SELECT id FROM auth.users LIMIT 0"}.items():
            try:
                with database, database.cursor() as cursor:
                    cursor.execute(command)
            except psycopg2.errors.InsufficientPrivilege as exc:
                denials[name] = exc.pgcode
            else:
                raise ValueError("The migration role unexpectedly reached a protected native relation")
    return {"role": role, "declared_schema_create": reports, "legacy_schema_create": legacy_schema,
            "storage_schema_create": storage_schema, "actual_denials": denials}


def execute_migration(contents, checksum):
    with closing(connect("TC_REPORT_MIGRATOR_DSN")) as database, database, database.cursor() as cursor:
        cursor.execute("SET LOCAL statement_timeout='15s'")
        cursor.execute("SELECT pg_advisory_xact_lock(42020001)")
        cursor.execute("""CREATE TABLE IF NOT EXISTS tc_report_extensions.applied_revisions (
                           revision integer PRIMARY KEY CHECK (revision BETWEEN 2000 AND 2999), name text, digest text NOT NULL)""")
        cursor.execute("SELECT name,digest FROM tc_report_extensions.applied_revisions WHERE revision=2001")
        existing = cursor.fetchone()
        if existing:
            demand(existing == (SOURCE.name, checksum), "Reserved migration revision is already bound to different SQL bytes")
            return "already_applied"
        cursor.execute(contents)
        cursor.execute("INSERT INTO tc_report_extensions.applied_revisions VALUES (2001,%s,%s)", (SOURCE.name, checksum))
    return "applied"


def exercise():
    baseline = check_legacy()
    before = snapshot()
    privileges = scoped_role()
    blob = SOURCE.read_bytes()
    checksum = digest(blob)
    demand(checksum == os.environ["TC_MIGRATION_SHA256"], "Native tenant uses different additive migration bytes")
    checked = [execute_migration(blob.decode("utf-8"), checksum), execute_migration(blob.decode("utf-8"), checksum)]
    after = snapshot()
    demand(checked == ["applied", "already_applied"] and before == after, "The fresh additive apply/repeat changed a protected baseline")
    current = check_legacy()
    left, right = baseline["report"], current["report"]
    without_report = lambda record: {key: value for key, value in record.items() if key != "report"}
    demand(left["report_id"] != right["report_id"] and left | {"report_id": None} == right | {"report_id": None}
           and without_report(baseline) == without_report(current), "Historical V0 behavior changed across the additive migration")
    owner = signin(OWNER)
    historic = request(f"/api/v0/reports/{left['report_id']}/export", owner, csv=True)
    closing_state = snapshot()["legacy_report_state"]["values"]
    demand(historic[0] == 200 and digest(historic[1]) == baseline["csv_sha256"]
           and closing_state == [(2, 2, 2)], "Legacy status/object did not survive the independent additive migration")
    return {"scope": "legacy-native-migration-v1", "native_legacy_baseline": baseline, "native_legacy_after_migration": current,
            "private_bucket": before["legacy_bucket"], "preserved_native_state": before, "same_native_state_after_migration": after,
            "role_boundary": privileges, "applied_migration": {"filename": SOURCE.name, "sha256": checksum, "results": checked},
            "original_report_retrieval_after_migration": digest(historic[1]), "closing_report_state": closing_state}


def close():
    contents = (LOCAL / "proof.json").read_bytes()
    pending = VAULT.with_suffix(".pending")
    with os.fdopen(os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400), "wb") as target:
        target.write(contents)
    os.link(pending, VAULT)
    pending.unlink()
    acknowledge = VAULT.with_suffix(".ack")
    for _ in range(220):
        if acknowledge.is_file():
            demand(acknowledge.read_text(encoding="ascii").strip() == digest(contents), "Host acknowledgement differs from the legacy migration seal")
            return
        time.sleep(0.25)
    raise TimeoutError("The host did not acknowledge the independent legacy migration seal")


class Health(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()


if __name__ == "__main__":
    if sys.argv[1:] == ["close"] and os.geteuid() == 0:
        close()
    elif sys.argv[1:] == ["serve"] and os.geteuid() == ROLE_UID:
        with (LOCAL / "proof.json").open("xb") as target:
            target.write(encode(exercise()))
        HTTPServer(("0.0.0.0", 8093), Health).serve_forever()
    else:
        raise PermissionError("Use the dedicated migration control or its trusted closing command")
