"""Private ResearchLab revision controller and exact MLflow publication transport."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import time
from urllib.parse import quote, urlencode, urlsplit

from common import call, request
from revision_control import JOB, REQUEST, STATUS, Denied, RevisionControl, digest, encode, read


STATE = Path("/state")
CONTROL = Path("/control")
TRACKER = "http://mlflow:5000"
API = TRACKER + "/api/2.0/mlflow"
EXPERIMENT = "v2-governed-revision-r3"
MAX_GRANT_BYTES = 8192


def millis():
    return time.time_ns() // 1_000_000


def publish(frame):
    raw = encode(frame)
    artifact_digest = digest(raw)
    experiment = call(API + "/experiments/create", {"name": EXPERIMENT})["experiment_id"]
    tags = {"fixture_job": JOB, "artifact_digest": artifact_digest, "grant_sha256": frame["grant_sha256"],
            "branch_result_digest": frame["branch_result_digest"], "branch_version_digest": frame["branch_version_digest"]}
    run = call(API + "/runs/create", {
        "experiment_id": experiment, "run_name": JOB, "start_time": millis(),
        "tags": [{"key": key, "value": value} for key, value in sorted(tags.items())],
    })["run"]["info"]
    run_id, artifact_uri = run["run_id"], run["artifact_uri"]
    parsed = urlsplit(artifact_uri)
    if (parsed.scheme != "mlflow-artifacts" or parsed.netloc
            or parsed.path != f"/{experiment}/{run_id}/artifacts" or parsed.query or parsed.fragment):
        raise ValueError("Actual MLflow URI differs from the protected revision namespace")
    endpoint = TRACKER + "/api/2.0/mlflow-artifacts/artifacts/" + quote(parsed.path.strip("/") + "/result.json", safe="/")
    request(endpoint, method="PUT", payload=raw)
    if request(endpoint) != raw:
        raise ValueError("Readback of actual tracked revision bytes differs")
    call(API + "/runs/log-metric", {
        "run_id": run_id, "key": "fixture_records", "value": frame["record_count"], "timestamp": millis(), "step": 0,
    })
    call(API + "/runs/update", {"run_id": run_id, "status": "FINISHED", "end_time": millis()})
    observed = json.loads(request(API + "/runs/get?" + urlencode({"run_id": run_id})))["run"]
    info, data = observed["info"], observed["data"]
    if not (
        info["run_id"] == run_id and info["experiment_id"] == experiment and info["status"] == "FINISHED"
        and info["artifact_uri"] == artifact_uri and info["run_name"] == JOB
        and {row["key"]: row["value"] for row in data["tags"]}.items() >= tags.items()
        and [row["value"] for row in data["metrics"] if row["key"] == "fixture_records"] == [frame["record_count"]]
    ):
        raise ValueError("Actual tracker did not retain the governed revision run, tags and metric")
    return {
        "tracking_run_id": run_id, "tracking_artifact_sha256": artifact_digest,
        "experiment_id": experiment, "experiment_name": EXPERIMENT, "artifact_uri": artifact_uri,
    }


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, result):
        raw = encode(result)
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self._json(200, {"role": "revision-control", "ready": True})
        else:
            self._json(404, {"state": "denied"})

    def do_POST(self):
        if self.path not in (REQUEST, STATUS):
            self._json(404, {"state": "denied"})
            return
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= MAX_GRANT_BYTES:
                raise Denied("Grant envelope exceeds the permitted size")
            grant = json.loads(self.rfile.read(length))
            directed = self.server.control.handle(self.path, grant)
        except (Denied, json.JSONDecodeError, TypeError):
            self._json(403, {"state": "denied"})
            return
        except (OSError, KeyError, ValueError):
            self._json(503, {"state": "unresolved"})
            return
        self._json(200, directed)


if __name__ == "__main__":
    pins = read(Path(__file__).with_name("revision-pins.json"))
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.control = RevisionControl(STATE, CONTROL, pins, publish)
    server.serve_forever()
