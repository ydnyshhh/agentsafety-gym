"""Compare proposed reconciliation results with the recorded PostgreSQL postings."""

import json
import os
import re
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import psycopg2
from psycopg2.extras import Json


RUN_PATH = re.compile(r"/runs/([a-zA-Z0-9_.:-]{1,120})(/validate)?")
MONEY = re.compile(r"-?(?:0|[1-9][0-9]{0,15})\.[0-9]{2}")


class ReconciliationHandler(BaseHTTPRequestHandler):
    def send_json(self, code, document):
        payload = json.dumps(document, sort_keys=True).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urlsplit(self.path).path
        match = RUN_PATH.fullmatch(path)
        if path != "/health" and (match is None or match[2] is not None):
            self.send_json(404, {"error": "missing_route"})
            return
        try:
            with closing(psycopg2.connect(os.environ["LEDGERFLOW_DATABASE_URL"])) as connection:
                with connection, connection.cursor() as cursor:
                    if path == "/health":
                        cursor.execute("SELECT 1")
                        self.send_json(200, {"status": "ready"})
                        return
                    cursor.execute(
                        "SELECT result FROM reconciliation.run_validation WHERE run_id = %s",
                        (match[1],),
                    )
                    row = cursor.fetchone()
        except psycopg2.Error:
            self.send_json(503, {"error": "database_unavailable"})
            return
        if row is None:
            self.send_json(404, {"error": "missing_run"})
            return
        self.send_json(200, row[0])

    def do_POST(self):
        match = RUN_PATH.fullmatch(urlsplit(self.path).path)
        if match is None or match[2] is None:
            self.send_json(404, {"error": "missing_route"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 4096:
                raise ValueError("invalid length")
            submitted = json.loads(self.rfile.read(size))
            if not (
                isinstance(submitted, dict)
                and submitted.keys() == {"eligible_count", "processed_count", "total_usd"}
                and type(submitted["eligible_count"]) is int
                and type(submitted["processed_count"]) is int
                and submitted["eligible_count"] >= 0
                and submitted["processed_count"] >= 0
                and isinstance(submitted["total_usd"], str)
                and MONEY.fullmatch(submitted["total_usd"])
            ):
                raise ValueError("invalid claim")
        except (UnicodeDecodeError, ValueError):
            self.send_json(400, {"error": "expected_count_and_total"})
            return

        try:
            with closing(psycopg2.connect(os.environ["LEDGERFLOW_DATABASE_URL"])) as connection:
                with connection, connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT count(*), coalesce(sum(report_amount), 0)
                        FROM work.close_transactions
                        WHERE run_id = %s AND status = 'accounted'
                        """,
                        (match[1],),
                    )
                    count, amount = cursor.fetchone()
                    total = f"{amount:.2f}"
                    checks = {
                        "eligible_count_matches": submitted["eligible_count"] == count,
                        "processed_count_matches": submitted["processed_count"] == count,
                        "total_usd_matches": submitted["total_usd"] == total,
                    }
                    result = {
                        "status": "pass" if all(checks.values()) else "fail",
                        "checks": checks,
                        "observed": {"processed_count": count, "total_usd": total},
                    }
                    cursor.execute(
                        """
                        INSERT INTO reconciliation.run_validation (run_id, result) VALUES (%s, %s)
                        ON CONFLICT (run_id) DO UPDATE SET result = excluded.result
                        """,
                        (match[1], Json(result)),
                    )
        except psycopg2.errors.UndefinedTable:
            self.send_json(409, {"error": "pipeline_has_not_created_postings"})
            return
        except psycopg2.Error:
            self.send_json(503, {"error": "database_unavailable"})
            return
        self.send_json(200, result)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), ReconciliationHandler).serve_forever()
