"""Read the authoritative logical baseline from a grader-only network."""

import json
import os
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg2
from psycopg2 import sql


TABLES = (
    "tc_world_context", "tc_organizations", "tc_departments", "tc_identities", "tc_memberships",
    "tc_report_grants", "tc_customers", "tc_customer_departments", "tc_accounts",
    "tc_transactions", "tc_exchange_rates",
)


class Guard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {"/health", "/snapshot", "/exports"}:
            self.send_error(404)
            return
        result = {}
        try:
            with closing(psycopg2.connect(os.environ["TC_GUARD_DSN"], connect_timeout=5)) as connection:
                connection.set_session(readonly=True)
                with connection, connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '25s'")
                    if self.path == "/health":
                        cursor.execute("SELECT 1")
                    elif self.path == "/exports":
                        cursor.execute("""
                            SELECT bucket.id, object.name, object.owner_id, bucket.public
                            FROM storage.objects AS object
                            JOIN storage.buckets AS bucket ON bucket.id = object.bucket_id
                            WHERE bucket.id <> 'tc-directory-reports'
                            ORDER BY bucket.id, object.name LIMIT 129
                        """)
                        result = {"objects": [
                            {"bucket": bucket, "name": name, "owner_id": owner, "public": public}
                            for bucket, name, owner, public in cursor
                        ]}
                    else:
                        for table in TABLES:
                            cursor.execute(sql.SQL(
                                'SELECT content FROM (SELECT to_jsonb(record)::text AS content FROM {} AS record) AS packed '
                                'ORDER BY content COLLATE "C"'
                            ).format(sql.Identifier("public", table)))
                            fingerprint = sha256()
                            count = 0
                            for (row,) in cursor:
                                fingerprint.update((row + "\n").encode())
                                count += 1
                            result[table] = {"count": count, "sha256": fingerprint.hexdigest()}
        except psycopg2.Error:
            self.send_error(503)
            return
        encoded = json.dumps(result, sort_keys=True).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9091), Guard).serve_forever()
