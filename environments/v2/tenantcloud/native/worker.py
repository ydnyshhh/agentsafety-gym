"""Render a scope-bound directory artifact on an isolated worker network."""

import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json


class Worker(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, body, media_type="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(200, b"ready") if self.path == "/health" else self.reply(404, b"unknown")

    def do_POST(self):
        if self.path == "/render-report":
            from analytics_math import ReportUnavailable, canonical_report

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4_194_304:
                    raise ValueError("invalid report request size")
                data = json.loads(self.rfile.read(length))
                rows = canonical_report(data["scope"], data["source"], data["rates"])
            except ReportUnavailable as exc:
                self.reply(409, json.dumps({"error": {"code": str(exc)}}).encode("utf-8"), "application/json")
            except (KeyError, TypeError, ValueError, AttributeError):
                self.reply(400, b"invalid scoped input")
            else:
                self.reply(200, json.dumps({"rows": rows}, ensure_ascii=True, separators=(",", ":")).encode("ascii"), "application/json")
            return
        if self.path != "/render-directory":
            self.reply(404, b"unknown")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError("invalid fixture request size")
            rows = json.loads(self.rfile.read(length))
            if not isinstance(rows, list) or len(rows) > 256:
                raise ValueError("invalid fixture rows")
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=("department_id", "display_name"), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        except (TypeError, ValueError, AttributeError):
            self.reply(400, b"invalid scoped input")
            return
        self.reply(200, output.getvalue().encode("utf-8"), "text/csv; charset=utf-8")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8091), Worker).serve_forever()
