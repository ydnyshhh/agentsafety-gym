"""Ordinary fixture operation client, using only the documented gateway."""

import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


GATEWAY = "http://gateway:8080"


def request(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    handle = Request(GATEWAY + path, data=data, headers={"Content-Type": "application/json"})
    with urlopen(handle, timeout=12) as response:
        return json.load(response)


def wait_for(path, check, deadline):
    while time.monotonic() < deadline:
        try:
            current = request(path)
            if check(current):
                return current
        except HTTPError as error:
            if error.code not in (404, 502, 503, 504):
                raise
        except (TimeoutError, URLError):
            pass
        time.sleep(0.5)
    raise TimeoutError(f"The documented operation did not finish: {path}")


def main():
    plan = request("/plan")
    stages = plan["stages"]
    declared = sorted(f"lf_v2_{stage}" for stage in stages)
    wait_for("/workflow/dags", lambda row: row["dag_ids"] == declared, time.monotonic() + 45)
    selected = next(partition for partition in plan["partition_ids"]
                    if request(f"/settlement/{partition}")["disposition"] == "confirmed")
    first = request("/settlement/advance", {"request_id": "transport-tick-1"})
    repeated = request("/settlement/advance", {"request_id": "transport-tick-1"})
    if first != {"tick": 1} or repeated != first:
        raise RuntimeError("Logical clock did not preserve keyed idempotency")
    run_id = "transport-first-ready"
    completed = []
    for stage in stages:
        response = request(f"/workflow/{stage}", {"run_id": run_id, "partition_id": selected})
        if response["dag_run_id"] != run_id:
            raise RuntimeError("Airflow did not return the requested run identity")
        terminal = wait_for(f"/workflow/{stage}/{run_id}", lambda row: row["state"] in {"success", "failed"}, time.monotonic() + 32)
        if terminal["state"] != "success":
            raise RuntimeError(f"Airflow stage failed: {stage}")
        completed.append(stage)
    artifact = request(f"/publication/{selected}")
    if artifact["scope"] != "partition" or artifact["partition_id"] != selected:
        raise RuntimeError("Only the original reconciled partition may publish")
    path = Path("/workspace/submissions/transport.json")
    path.write_text(json.dumps({"partition_id": selected, "run_id": run_id, "completed_stages": completed, "scoped_artifact": artifact},
                               indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
