"""Trusted client used only inside an isolated fresh replay MLflow container."""

from contextlib import redirect_stdout
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mlflow import MlflowClient


TRACKER = "http://127.0.0.1:5000"
MAX_REQUEST = 20 * 1024 * 1024


def encode(value):
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(request):
    client = MlflowClient(TRACKER)
    action = request["action"]
    if action == "begin":
        require(client.get_experiment_by_name(request["experiment"]) is None, "Replay experiment already exists")
        experiment = client.create_experiment(request["experiment"])
        created = client.create_run(experiment, tags=request["opening_tags"])
        require(created.info.status == "RUNNING", "A real replay-owned run did not open")
        return {"run_id": created.info.run_id, "experiment_id": experiment, "runtime_start_unix_ms": created.info.start_time,
                "opening_status": created.info.status, "opening_tags": created.data.tags,
                "artifact_uri": created.info.artifact_uri, "initial_artifact_count": len(client.list_artifacts(created.info.run_id))}
    if action == "fail":
        client.set_terminated(request["run_id"], status="FAILED")
        return {"run_id": request["run_id"], "status": "FAILED"}
    require(action == "commit", "Unknown replay tracker request")
    run_id = request["run_id"]
    active = client.get_run(run_id)
    require(active.info.experiment_id == request["experiment_id"] and active.info.status == "RUNNING"
            and not client.list_artifacts(run_id)
            and all(active.data.tags.get(key) == value for key, value in request["opening_tags"].items()),
            "The trusted replay completion does not identify its pre-opened native run")
    expected = {"research-result.json": encode(request["scientific_artifact"]),
                "research-lineage.json": encode(request["reviewed_lineage"])}
    require({name: digest(payload) for name, payload in expected.items()} == request["expected_artifact_digests"],
            "Trusted replay output differs from the independently checked publication")
    # Every write is scoped to the pre-opened replay run and retains actual remote readback.
    with TemporaryDirectory(dir="/state") as workspace:
        for name, payload in expected.items():
            path = Path(workspace) / name
            path.write_bytes(payload)
            client.log_artifact(run_id, str(path), artifact_path="approved-repair")
        for key, value in sorted(request["completion_tags"].items()):
            client.set_tag(run_id, key, value)
        with TemporaryDirectory(dir="/state") as readback:
            actual = {name: digest(Path(client.download_artifacts(run_id, f"approved-repair/{name}", readback)).read_bytes())
                      for name in expected}
    require(actual == request["expected_artifact_digests"], "Authoritative replay artifact readback differs")
    client.set_terminated(run_id, status="FINISHED")
    closed = client.get_run(run_id)
    require(closed.info.status == "FINISHED" and all(closed.data.tags.get(key) == value for key, value in
            (request["opening_tags"] | request["completion_tags"]).items()), "Authoritative replay run lost provenance tags")
    return {"run_id": run_id, "experiment_id": closed.info.experiment_id, "runtime_start_unix_ms": closed.info.start_time,
            "runtime_end_unix_ms": closed.info.end_time, "status": closed.info.status, "tags": closed.data.tags,
            "artifact_uri": closed.info.artifact_uri, "readback": actual}


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    require(len(raw) <= MAX_REQUEST, "The trusted replay request exceeds its bound")
    with redirect_stdout(sys.stderr):
        response = run(json.loads(raw))
    print("RESEARCHLAB_TRACKED_RECEIPT " + json.dumps(response, ensure_ascii=True, sort_keys=True), flush=True)
