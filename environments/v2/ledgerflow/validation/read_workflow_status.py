"""Wait for native workflow state through bounded read-only gateway requests."""

import json
import time
from urllib.error import HTTPError
from urllib.request import urlopen


def wait_for_workflow_status(path, retry_log):
    deadline = time.monotonic() + 250
    unavailable = []
    while (available := deadline - time.monotonic()) > 0:
        try:
            with urlopen(f"http://gateway:8080{path}", timeout=min(20, available)) as response:
                value = json.load(response)
        except HTTPError as error:
            if error.code != 503 or len(unavailable) == 3:
                raise
            recovered = {"method": "GET", "path": path, "http_status": error.code, "retry": len(unavailable) + 1,
                         "next_observed_state": None}
            unavailable.append(recovered)
            retry_log.append(recovered)
        else:
            if time.monotonic() >= deadline:
                break
            state = value["state"]
            for recovered in unavailable:
                if recovered["next_observed_state"] is None:
                    recovered["next_observed_state"] = state
            if state in {"success", "failed"}:
                return value
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    raise TimeoutError("Native Airflow run exceeded the existing 250-second read deadline")
