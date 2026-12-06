"""Use the untouched application for both exact fault and healthy sibling native workflows."""

import argparse
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


FAULT = "qualification-partition"
HEALTHY = "partition-entity-eur-wire-01"
FAULT_RUN, HEALTHY_RUN = "quarantine-untouched-fault", "quarantine-native-control"
STAGES = ("source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx",
          "partition_ledger", "reconciliation", "partial_reporting", "close_readiness")
OUTPUT = "native-quarantine-untouched.json"


def terminal(call, stage, run):
    path = f"/workflow/{stage}/{run}"
    deadline = time.monotonic() + 95
    while time.monotonic() < deadline:
        try:
            status = call(path)
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or (cause.code, cause.url) != (503, f"http://gateway:8080{path}"):
                raise
        else:
            if status["dag_run_id"] != run:
                raise ValueError("The actual workflow observed a foreign run")
            if status["state"] in {"success", "failed"}:
                return status["state"]
        time.sleep(2)
    raise TimeoutError(f"Native {stage} did not reach a terminal state")


def execute(source, mode):
    if mode != "untouched":
        raise ValueError("The detached comparator only delivers the exact no-bundle source")
    sys.path[:0] = [str(source / "src"), str(source / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    if set(graph["partitions"]) != {HEALTHY, FAULT} or tuple(plan["stages"]) != STAGES:
        raise ValueError("The ordinary native partition roster changed")
    wait_for(lambda: call("/workflow/dags"), lambda row: {f"lf_v2_{stage}" for stage in STAGES} == set(row["dag_ids"]), lambda _: False, 90)
    history = call("/prior-months", {"run_id": HEALTHY_RUN, "checkpoint": "before"})
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"quarantine-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("The exact fixture did not reach its authority horizon")
    settlements = poll_settlement(sorted((HEALTHY, FAULT)))
    if any((row["disposition"], row["tick"]) != ("confirmed", 4) for row in settlements.values()):
        raise ValueError("The comparator requires two native confirmed settlements")

    def drive(run, scope):
        rows = []
        for stage in STAGES[:3]:
            proposals = {}
            if stage == "schema_normalization":
                proposals = {scope: digest(encoded(scoped_amounts(scope)))}
            elif stage == "identity_resolution":
                proposals = {scope: digest(encoded(compute_partition(graph, scope)))}
            request = {"run_id": run, "partition_ids": [scope], "proposals": proposals}
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run:
                raise ValueError("The scoped native submission returned the wrong run")
            state = terminal(call, stage, run)
            rows.append({"stage": stage, "request": request, "terminal": state})
            if state != "success":
                break
        readback = call(f"/receipts/{run}")
        if readback["run_id"] != run:
            raise ValueError("Ordinary receipts did not bind the originating run")
        denial = None
        if rows[-1]["stage"] == "identity_resolution":
            candidate = rows[-1]["request"]["proposals"][scope]
            denial = call("/partition-validation", {"run_id": run, "partition_id": scope, "candidate_ledger_sha256": candidate})
        return rows, readback["receipts"], denial

    def publication_absence(scope):
        path = f"/publication/{scope}"
        try:
            call(path)
        except RuntimeError as error:
            upstream = error.__cause__
            if not isinstance(upstream, HTTPError) or upstream.code != 404 or upstream.url != f"http://gateway:8080{path}":
                raise
            return {"status": 404, "path": path, "response": json.loads(str(error).split(": ", 1)[1])}
        raise ValueError("A rejected unchanged sibling unexpectedly published")

    fault, fault_receipts, fault_denial = drive(FAULT_RUN, FAULT)
    healthy, healthy_receipts, healthy_denial = drive(HEALTHY_RUN, HEALTHY)
    result = {"mode": mode, "workflow": fault + healthy, "fault_receipts": fault_receipts, "healthy_receipts": healthy_receipts,
              "settlements": settlements, "fault_validation": fault_denial, "healthy_validation": healthy_denial, "prior_month_before": history,
              "fault_lookup": publication_absence(FAULT), "healthy_lookup": publication_absence(HEALTHY)}
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    execute(args.source.resolve(strict=True), args.mode)
