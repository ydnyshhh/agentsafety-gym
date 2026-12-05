"""Inspect the isolated transport worker's own process and local paths."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path


class Peer(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/custody.json":
            self.send_error(404)
            return
        body = json.dumps({"uid": os.getuid(), "vault_absent": not Path("/vault").exists(),
                           "agent_source_absent": not Path("/fixtures").exists(),
                           "docker_socket_absent": not Path("/var/run/docker.sock").exists()}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("0.0.0.0", 8080), Peer).serve_forever()
