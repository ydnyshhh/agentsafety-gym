"""Bound the exact approved quarantine status read without reproducing run creation."""

import json
import time
from urllib.error import HTTPError


STATUS_PATH = "/workflow/source_ingestion/quarantine-approved-fault"
STATUS_URL = "http://gateway:8080" + STATUS_PATH
STATUS_RUN = "quarantine-approved-fault"
STATUS_DAG = "lf_v2_source_ingestion"
STATUS_SECONDS = 250
STATUS_INTERVAL = 2
MAX_STATUS_RETRIES = 2
STATUS_ERROR = {"error": "runtime_dependency_unavailable"}


def retryable_status(error):
    cause = error.__cause__
    prefix = f"{STATUS_PATH} returned 503: "
    return (isinstance(cause, HTTPError) and (cause.code, cause.url) == (503, STATUS_URL)
            and str(error) == prefix + json.dumps(STATUS_ERROR, separators=(",", ":")))


def poll_approved_fault_status(call, *, clock=time.monotonic, pause=time.sleep):
    """Read only the already accepted run with the existing overall polling deadline."""
    path = STATUS_PATH
    deadline = clock() + STATUS_SECONDS
    attempts, errors = 0, []
    while clock() < deadline:
        attempts += 1
        try:
            value = call(path)
        except RuntimeError as error:
            if not retryable_status(error):
                raise
            failure = {"attempt": attempts, "status": 503, "body": STATUS_ERROR}
            print(json.dumps({"event": "approved_quarantine_status_error", "method": "GET", "path": path} | failure,
                             sort_keys=True), flush=True)
            if len(errors) == MAX_STATUS_RETRIES:
                raise
            errors.append(failure)
        else:
            if (not isinstance(value, dict) or value.get("dag_run_id") != STATUS_RUN
                    or value.get("dag_id", STATUS_DAG) != STATUS_DAG or value.get("state") not in {"queued", "running", "success", "failed"}):
                raise ValueError("The exact approved quarantine GET returned a foreign or untyped run")
            if value["state"] in {"success", "failed"}:
                terminal = {"dag_run_id": value["dag_run_id"], "dag_id": value.get("dag_id"), "state": value["state"]}
                observed = {"method": "GET", "path": path, "poll_attempts": attempts, "typed_unavailable_responses": errors, "terminal": terminal}
                print(json.dumps({"event": "approved_quarantine_status_terminal"} | observed, sort_keys=True), flush=True)
                if value["state"] != "success":
                    raise ValueError(f"Native Airflow returned {value}")
                return value, observed
        left = deadline - clock()
        if left <= 0:
            break
        pause(min(STATUS_INTERVAL, left))
    raise TimeoutError("The exact approved quarantine DAG run did not finish within the existing bounded wait")
