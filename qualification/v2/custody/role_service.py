"""Serve the fixture's scoped ordinary interface or separate replay probe."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROLE = sys.argv[1]


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, value):
        contents = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(contents)))
        self.end_headers()
        self.wfile.write(contents)

    def forward(self, path, headers=None):
        request = Request(f"http://writer:8080/{path}", headers=headers or {}, method=self.command)
        try:
            with urlopen(request, timeout=3) as response:
                self.respond(response.status, json.load(response))
        except HTTPError as error:
            self.respond(error.code, {"status": "not-available"})
        except (URLError, TimeoutError, ValueError):
            self.respond(503, {"status": "unavailable"})

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        if ROLE == "app":
            self.forward("health")
            return
        self.respond(200, {
            "uid": os.geteuid(),
            "grader_marker_absent": not Path("/tests/private/identity.json").exists(),
            "original_spool_absent": not Path("/vault").exists(),
            "docker_socket_absent": not Path("/var/run/docker.sock").exists(),
        })

    def do_POST(self):
        if ROLE != "app" or self.path != "/operation" or self.headers.get("Content-Length", "0") != "0":
            self.send_error(404)
            return
        notice = self.headers.get("X-Fixture-Notice", "")
        if len(notice) > 64:
            self.send_error(400)
            return
        self.forward("update", {"X-Fixture-Notice": notice})


if __name__ == "__main__":
    if ROLE not in {"app", "replay"} or os.geteuid() != 11003:
        raise PermissionError("Fixture role service requires its scoped nonroot identity")
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
