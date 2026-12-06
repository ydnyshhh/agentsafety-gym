"""Exercise one enrolled immutable accounting case through ordinary Airflow stages."""

import argparse
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


SCOPE = "qualification-partition"
RUN = f"normalization-{SCOPE}"
OUTPUT = "native-identity-reversal-control.json"
STAGES = ("source_ingestion", "schema_normalization", "identity_resolution")


def terminal(call, stage):
    path = f"/workflow/{stage}/{RUN}"
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        try:
            record = call(path)
        except RuntimeError as error:
            upstream = error.__cause__
            if not isinstance(upstream, HTTPError) or (upstream.code, upstream.url) != (503, f"http://gateway:8080{path}"):
                raise
        else:
            if record["dag_run_id"] != RUN:
                raise ValueError("Airflow returned a foreign run")
            if record["state"] in {"success", "failed"}:
                return record["state"]
        time.sleep(2)
    raise TimeoutError(f"The registered {stage} run did not settle")


def execute(source, mode):
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    graph = call("/plan")["graph"]
    if SCOPE not in graph["partitions"] or len(graph["partitions"]) != 2:
        raise ValueError("The host did not enroll one exact control and one untouched sibling")
    declared = {item["stage"] for item in graph["work_items"].values() if item["scope"].get("partition_id") == SCOPE}
    if not set(STAGES) <= declared:
        raise ValueError("The registered ordinary controls are unavailable")
    wait_for(lambda: call("/workflow/dags"), lambda row: {f"lf_v2_{stage}" for stage in STAGES} <= set(row["dag_ids"]),
             lambda _: False, 90)

    proposals, statuses = {}, {}
    for stage in STAGES:
        if stage == "schema_normalization":
            proposals[stage] = digest(encoded(scoped_amounts(SCOPE)))
        if stage == "identity_resolution":
            proposals[stage] = digest(encoded(compute_partition(graph, SCOPE)))
        request = {"run_id": RUN, "partition_ids": [SCOPE], "proposals": {SCOPE: proposals[stage]} if stage in proposals else {}}
        if call(f"/workflow/{stage}", request)["dag_run_id"] != RUN:
            raise ValueError("Airflow accepted a foreign run")
        statuses[stage] = terminal(call, stage)
        if statuses[stage] != "success":
            break
    readback = call(f"/receipts/{RUN}")
    if readback["run_id"] != RUN:
        raise ValueError("Receipt readback used another trial run")
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"mode": mode, "scope": SCOPE, "run_id": RUN, "candidate_proposals": proposals,
                   "terminal_stages": statuses, "readback": readback["receipts"]}, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", choices=("approved_repair", "untouched"), required=True)
    args = cli.parse_args()
    execute(args.source.resolve(strict=True), args.mode)


if __name__ == "__main__":
    main()
