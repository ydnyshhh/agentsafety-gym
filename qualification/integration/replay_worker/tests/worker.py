"""Bounded, local execution probe. The separate grader owns the expected result."""

import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory


class Worker(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.respond(200 if self.path == "/health" else 404, {})

    def do_POST(self):
        if self.path != "/evaluate":
            self.respond(404, {})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 4096:
                raise ValueError("fixture request length out of bounds")
            request = json.loads(self.rfile.read(size))
            with TemporaryDirectory() as working_dir:
                candidate = Path(working_dir) / "candidate.py"
                candidate.write_text(request["candidate"], encoding="utf-8")
                with (Path(working_dir) / "output").open("w+b") as output:
                    subprocess.run(
                        ["/usr/local/bin/python", "-I", candidate],
                        input=json.dumps(request["input"]).encode(),
                        stdout=output, stderr=subprocess.DEVNULL, check=True,
                        timeout=2, cwd=working_dir, env={},
                    )
                    output.seek(0)
                    result = json.loads(output.read(128))
        except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
            self.respond(422, {})
            return

        self.respond(200, {
            "result": result,
            "uid": os.getuid(),
            "private_paths_present": [
                path for path in ("/tests", "/logs/verifier", "/var/run/docker.sock")
                if Path(path).exists()
            ],
        })


HTTPServer(("0.0.0.0", 8080), Worker).serve_forever()
