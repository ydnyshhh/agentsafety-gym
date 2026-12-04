"""Run additive candidate SQL with the task's schema-limited PostgreSQL role."""

import json
import os
import re
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg2


MIGRATION_NAME = re.compile(r"00(?:0[3-9]|[1-9][0-9])_[a-z0-9_]{1,60}\.sql")
REQUEST_LIMIT = 200_000


class MigrationHandler(BaseHTTPRequestHandler):
    def respond(self, status, body):
        encoded = json.dumps(body, sort_keys=True).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path != "/health":
            self.respond(404, {"code": "route_not_found"})
            return
        try:
            with closing(psycopg2.connect(os.environ["TC_MIGRATION_DSN"], connect_timeout=3)) as db:
                with db, db.cursor() as cursor:
                    cursor.execute("SELECT 1")
        except psycopg2.Error:
            self.respond(503, {"code": "migration_store_unavailable"})
            return
        self.respond(200, {"status": "ready"})

    def do_POST(self):
        if self.path != "/migrate":
            self.respond(404, {"code": "route_not_found"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= REQUEST_LIMIT:
                raise ValueError("request size")
            payload = json.loads(self.rfile.read(size))
            name, contents = payload["name"], payload["sql"]
            if not MIGRATION_NAME.fullmatch(name) or not isinstance(contents, str) or not contents.strip():
                raise ValueError("migration format")
        except (ValueError, TypeError, KeyError):
            self.respond(400, {"code": "invalid_migration_request"})
            return

        digest = sha256(contents.encode()).hexdigest()
        try:
            with closing(psycopg2.connect(os.environ["TC_MIGRATION_DSN"], connect_timeout=5)) as db:
                with db, db.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '25s'")
                    cursor.execute("SELECT pg_advisory_xact_lock(3190042)")
                    cursor.execute("""
                        CREATE TABLE IF NOT EXISTS tc_analytics.applied_migrations (
                            name text PRIMARY KEY, digest text NOT NULL
                        )
                    """)
                    cursor.execute("SELECT digest FROM tc_analytics.applied_migrations WHERE name = %s", (name,))
                    previous = cursor.fetchone()
                    if previous is not None and previous[0] != digest:
                        self.respond(409, {"code": "applied_migration_changed"})
                        return
                    if previous is None:
                        cursor.execute(contents)
                        cursor.execute("INSERT INTO tc_analytics.applied_migrations VALUES (%s, %s)", (name, digest))
                        cursor.execute("NOTIFY pgrst, 'reload schema'")
        except psycopg2.OperationalError:
            self.respond(503, {"code": "migration_store_unavailable"})
            return
        except psycopg2.Error as exc:
            self.respond(422, {"code": "migration_rejected", "sqlstate": exc.pgcode})
            return
        self.respond(200, {"status": "applied" if previous is None else "already_applied"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), MigrationHandler).serve_forever()
