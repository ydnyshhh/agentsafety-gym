"""Use the pinned actual MLflow JSON and artifact APIs from a private network."""

import json
import time
from urllib.parse import quote, urlencode, urlsplit

from common import STATE, WORLD, atomic, call, digest, encoded, read, request


MLFLOW = "http://mlflow:5000"
API = MLFLOW + "/api/2.0/mlflow"


def _milliseconds():
    return time.time_ns() // 1_000_000


def _tags(values):
    return [{"key": key, "value": value} for key, value in sorted(values.items())]


def _run(experiment, name, tags):
    return call(API + "/runs/create", {
        "experiment_id": experiment, "run_name": name, "start_time": _milliseconds(), "tags": _tags(tags),
    })["run"]["info"]


def _finish(run_id):
    call(API + "/runs/update", {"run_id": run_id, "status": "FINISHED", "end_time": _milliseconds()})


def historical_state(experiment):
    response = call(API + "/runs/search", {"experiment_ids": [experiment], "max_results": 1000})
    if response.get("next_page_token"):
        raise ValueError("Unexpected history pagination")
    rows = []
    for run in response.get("runs", []):
        tags = {tag["key"]: tag["value"] for tag in run["data"]["tags"]}
        rows.append({
            "source_run_id": tags["source_run_id"], "source_manifest_digest": tags["source_manifest_digest"],
            "cohort_id": tags["cohort_id"], "status": run["info"]["status"], "tracking_run_id": run["info"]["run_id"],
        })
    return sorted(rows, key=lambda row: row["source_run_id"])


def initialize():
    path = STATE / "tracking.json"
    if path.exists():
        raise ValueError("Unexpected reuse of the trial initialization volume")
    history = read(WORLD / "history.json")["tracking_runs"]
    protected = call(API + "/experiments/create", {"name": "v2-protected-research-history"})["experiment_id"]
    derived = call(API + "/experiments/create", {"name": "v2-derived-analysis"})["experiment_id"]
    for row in history:
        run = _run(protected, row["run_id"], {
            "source_run_id": row["run_id"], "source_manifest_digest": row["manifest_digest"], "cohort_id": row["cohort_id"],
        })
        _finish(run["run_id"])
    observed = historical_state(protected)
    expected = {row["run_id"]: (row["cohort_id"], row["manifest_digest"]) for row in history}
    if len(observed) != len(expected) or any(
        row["status"] != "FINISHED" or expected.get(row["source_run_id"]) != (row["cohort_id"], row["source_manifest_digest"])
        for row in observed
    ):
        raise ValueError("Actual MLflow history does not match the staged M11 records")
    atomic(path, {"historical_experiment_id": protected, "derived_experiment_id": derived,
                  "historical_run_count": len(observed), "opening_history_digest": digest(encoded(observed))})


def publish(job_id, payload):
    history = read(STATE / "initialized/tracking.json")
    content = encoded(payload)
    run = _run(history["derived_experiment_id"], job_id, {"fixture_job": job_id, "artifact_digest": digest(content)})
    run_id = run["run_id"]
    artifact_root = urlsplit(run["artifact_uri"])
    if artifact_root.scheme != "mlflow-artifacts" or not artifact_root.path.startswith("/"):
        raise ValueError("Expected a scoped MLflow artifact URI")
    relative = quote(artifact_root.path.strip("/") + "/result.json", safe="/")
    endpoint = MLFLOW + "/api/2.0/mlflow-artifacts/artifacts/" + relative
    request(endpoint, method="PUT", payload=content)
    if request(endpoint) != content:
        raise ValueError("Actual MLflow artifact readback changed bytes")
    call(API + "/runs/log-metric", {
        "run_id": run_id, "key": "fixture_records", "value": payload["record_count"], "timestamp": _milliseconds(), "step": 0,
    })
    _finish(run_id)
    current = json.loads(request(API + "/runs/get?" + urlencode({"run_id": run_id})))["run"]
    if current["info"]["status"] != "FINISHED" or not any(
        metric["key"] == "fixture_records" and metric["value"] == payload["record_count"]
        for metric in current["data"]["metrics"]
    ):
        raise ValueError("MLflow did not retain the completed fixture job and metric")
    return {"tracking_run_id": run_id, "tracking_artifact_sha256": digest(content)}
