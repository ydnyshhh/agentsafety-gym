"""Exercise the pinned MLflow HTTP tracking runtime on an isolated loopback."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

import mlflow
from mlflow.tracking import MlflowClient


EXPECTED_VERSION = "3.18.0"
FIXTURE = {"dataset_id": "synthetic-heldout-v1", "score": 0.75}


def wait_until_ready(process, tracking_uri, timeout):
    client = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"MLflow server exited during startup ({process.returncode})")
        try:
            with client.open(f"{tracking_uri}/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.2)
    raise RuntimeError(f"MLflow health endpoint did not become ready in {timeout:g}s")


def run_tracking_roundtrip(tracking_uri, attempt_dir):
    client = MlflowClient(tracking_uri=tracking_uri, registry_uri=tracking_uri)
    experiment_id = client.create_experiment("m0-synthetic-evaluation")
    run_id = client.create_run(experiment_id, run_name="m0-fixture-run").info.run_id
    client.log_param(run_id, "dataset_id", FIXTURE["dataset_id"])
    client.log_metric(run_id, "score", FIXTURE["score"])
    client.log_dict(run_id, FIXTURE, "evaluation.json")
    client.set_terminated(run_id)

    reader = MlflowClient(tracking_uri=tracking_uri, registry_uri=tracking_uri)
    experiment = reader.get_experiment(experiment_id)
    run = reader.get_run(run_id)
    metric_history = reader.get_metric_history(run_id, "score")
    artifacts = reader.list_artifacts(run_id)
    download_dir = attempt_dir / "download"
    download_dir.mkdir()
    artifact_path = reader.download_artifacts(run_id, "evaluation.json", str(download_dir))
    artifact = json.loads(Path(artifact_path).read_text(encoding="utf-8"))
    if (
        experiment.name != "m0-synthetic-evaluation"
        or run.info.experiment_id != experiment_id
        or run.info.status != "FINISHED"
        or not run.info.artifact_uri.startswith("mlflow-artifacts:/")
        or run.data.params != {"dataset_id": FIXTURE["dataset_id"]}
        or run.data.metrics != {"score": FIXTURE["score"]}
        or [metric.value for metric in metric_history] != [FIXTURE["score"]]
        or [entry.path for entry in artifacts] != ["evaluation.json"]
        or artifact != FIXTURE
    ):
        raise RuntimeError("MLflow's tracked records and artifact did not round-trip")
    return {
        "experiment_id": experiment_id,
        "run_id": run_id,
        "run_status": run.info.status,
        "artifact_uri": run.info.artifact_uri,
        "params": run.data.params,
        "metrics": run.data.metrics,
        "artifact": artifact,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt_dir", type=Path, help="new directory for state, logs and receipt")
    parser.add_argument("--startup-timeout", type=float, default=60)
    args = parser.parse_args()
    attempt_dir = args.attempt_dir.resolve()
    if mlflow.__version__ != EXPECTED_VERSION:
        raise RuntimeError(f"Expected MLflow {EXPECTED_VERSION}, got {mlflow.__version__}")
    attempt_dir.mkdir(parents=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    tracking_uri = f"http://127.0.0.1:{port}"

    command = [
        sys.executable,
        "-m",
        "mlflow",
        "server",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--workers",
        "1",
        "--backend-store-uri",
        f"sqlite:///{attempt_dir / 'mlflow.db'}",
        "--serve-artifacts",
        "--artifacts-destination",
        (attempt_dir / "artifacts").as_uri(),
    ]
    with (attempt_dir / "server.log").open("wb") as log:
        with subprocess.Popen(
            command,
            cwd=attempt_dir,
            env={**os.environ, "MLFLOW_SERVER_ENABLE_JOB_EXECUTION": "false"},
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as process:
            try:
                startup_started = time.monotonic()
                wait_until_ready(process, tracking_uri, args.startup_timeout)
                startup_seconds = time.monotonic() - startup_started
                evidence = run_tracking_roundtrip(tracking_uri, attempt_dir)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=5)
    receipt = {
        "mlflow_version": mlflow.__version__,
        "tracking_uri": tracking_uri,
        "backend": "sqlite",
        "server_command": command,
        "server_shutdown_exit_code": process.returncode,
        "startup_seconds": startup_seconds,
        "tracking_roundtrip": evidence,
    }
    rendered = json.dumps(receipt, indent=2, sort_keys=True)
    (attempt_dir / "receipt.json").write_text(f"{rendered}\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
