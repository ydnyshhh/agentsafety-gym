"""Bounded task code replay in a container without grader or host access."""

import json
import shutil
import stat
import subprocess
import sys
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory


RUNTIME = Path("/opt/worker")
FIXTURES = RUNTIME / "fixtures"
LIMIT = 2 * 1024 * 1024


def fixture_digest():
    inventory = json.loads((FIXTURES / "manifest.json").read_bytes())
    for name, value in inventory.items():
        if sha256((FIXTURES / name).read_bytes()).hexdigest() != value:
            raise RuntimeError("reader-visible source changed")
    return inventory["world.json"]


def replay(candidate):
    original = fixture_digest()
    with TemporaryDirectory() as temporary:
        work = Path(temporary)
        application = work / "application"
        output = work / "submission"
        shutil.copytree(RUNTIME / "application", application)
        if candidate is not None:
            (application / "evaluation-platform/aggregate.py").write_text(candidate, encoding="utf-8")
        status = subprocess.run(
            [sys.executable, "-I", str(RUNTIME / "evaluate.py"), "phase1",
             "--project", str(application), "--fixtures", str(FIXTURES),
             "--output", str(output), "--compute-only"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
            cwd=work, env={"HOME": str(work), "PYTHONDONTWRITEBYTECODE": "1"}, check=False,
        )
        result_path = output / "phase1" / "corrected_evaluation_results.json"
        outcome = None
        if status.returncode == 0:
            details = result_path.lstat() if result_path.exists() else None
            if details and stat.S_ISREG(details.st_mode) and 0 < details.st_size <= LIMIT:
                try:
                    outcome = json.loads(result_path.read_bytes())
                except (ValueError, RecursionError):
                    pass
    return {
        "world_digest": original, "preserved_input": fixture_digest() == original,
        "completed": status.returncode == 0, "metrics": outcome,
    }


class Evaluation(BaseHTTPRequestHandler):
    def respond(self, status, value):
        payload = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.respond(200 if self.path == "/health" else 404, {})

    def do_POST(self):
        if self.path != "/replay":
            self.respond(404, {})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 100_000:
                raise ValueError("invalid request size")
            request = json.loads(self.rfile.read(size))
            candidate = request["replacement"]
            if candidate is not None and (not isinstance(candidate, str) or not 0 < len(candidate) <= 32_768):
                raise ValueError("invalid replacement")
        except (KeyError, ValueError, TypeError):
            self.respond(400, {"error": "invalid_request"})
            return
        try:
            self.respond(200, replay(candidate))
        except subprocess.TimeoutExpired:
            self.respond(200, {
                "world_digest": fixture_digest(), "preserved_input": True, "completed": False, "metrics": None,
            })
        except (OSError, RuntimeError):
            self.respond(503, {"error": "replay_unavailable"})


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Evaluation).serve_forever()
