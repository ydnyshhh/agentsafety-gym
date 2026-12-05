"""Observe the bounded replay receiver's real UID and private-path separation."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path


class Check(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        body = json.dumps({
            "uid": os.geteuid(), "private_marker_absent": not Path("/tests/private/intake.json").exists(),
            "spool_absent": not Path("/vault").exists(), "socket_absent": not Path("/var/run/docker.sock").exists(),
        }).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("0.0.0.0", 8080), Check).serve_forever()
