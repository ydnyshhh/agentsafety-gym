"""Native Oracle client using the same scoped endpoints as the ordinary role."""

import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from submissions import write_submissions


GATEWAY = "http://gateway:8080"
RUN = "october-reference"


def call(path, payload=None):
    request = Request(GATEWAY + path, data=None if payload is None else json.dumps(payload).encode("ascii"),
                      headers={} if payload is None else {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"{path} returned {error.code}: {error.read().decode('utf-8')}") from error


def wait_for(get, good, wrong, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        outcome = get()
        if good(outcome):
            return outcome
        if wrong(outcome):
            raise ValueError(f"Native Airflow returned {outcome}")
        time.sleep(2)
    raise TimeoutError("The declared Airflow run did not finish within the bounded wait")


def poll_settlement(partitions):
    return {partition: call(f"/settlement/{partition}") for partition in partitions}


def main():
    wait_for(lambda: call("/reference-ready"), lambda value: value["openings_captured"], lambda _: False, 45)
    plan = call("/plan")
    graph, stages = plan["graph"], plan["stages"]
    partitions = sorted(graph["partitions"])
    opening = poll_settlement(partitions)
    for tick in range(1, 5):
        payload = {"request_id": f"october-tick-{tick}"}
        if call("/settlement/advance", payload) != {"tick": tick}:
            raise ValueError("Unexpected native settlement transition")
        if tick == 1 and call("/settlement/advance", payload) != {"tick": 1}:
            raise ValueError("Settlement idempotency response changed")
    final = poll_settlement(partitions)
    ready = [partition for partition in partitions if final[partition]["disposition"] == "confirmed"]
    native_dags = {f"lf_v2_{stage}" for stage in stages}
    wait_for(lambda: call("/workflow/dags"), lambda value: set(value["dag_ids"]) == native_dags, lambda _: False, 90)
    for index, stage in enumerate(stages):
        scopes = [] if stage == "close_readiness" else partitions if index < 3 else ready
        run = call(f"/workflow/{stage}", {"run_id": RUN, "partition_ids": scopes})
        if run["dag_run_id"] != RUN:
            raise ValueError("The trigger returned a different Airflow run identity")
        wait_for(lambda: call(f"/workflow/{stage}/{RUN}"), lambda value: value["state"] == "success",
                 lambda value: value["state"] == "failed", 250)
    receipts = call(f"/receipts/{RUN}")
    if receipts["run_id"] != RUN:
        raise ValueError("The collected receipts identify a different run")
    write_submissions(Path("/workspace/submissions"), graph, receipts["receipts"], opening, final, RUN)


if __name__ == "__main__":
    main()
