"""Drive the ordinary opening and independently authorized healthy census Airflow sweeps."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


SCOPE = "healthy-replay-batch"
OPENING, REPLAY = "healthy-replay-opening", "healthy-replay-census"
STAGES = ("source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx", "partition_ledger", "reconciliation", "partial_reporting")
OUTPUT = "native-healthy-replay-census.json"


def rejected(call, path, payload=None):
    try:
        call(path, payload)
    except RuntimeError as error:
        cause = error.__cause__
        if isinstance(cause, HTTPError) and (cause.code, cause.url) == (409, f"http://gateway:8080{path}"):
            return 409
        raise
    raise ValueError("The bounded operation was unexpectedly available")


def terminal(call, stage, run):
    path = f"/workflow/{stage}/{run}"
    deadline = time.monotonic() + 95
    while time.monotonic() < deadline:
        try:
            result = call(path)
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or (cause.code, cause.url) != (503, f"http://gateway:8080{path}"):
                raise
        else:
            if result["dag_run_id"] != run:
                raise ValueError("Native Airflow returned a foreign scoped workflow")
            if result["state"] in {"success", "failed"}:
                return result["state"]
        time.sleep(2)
    raise TimeoutError(f"Native Airflow stage {stage} did not finish in {run}")


def execute(source, mode):
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger import compute
    from ledgerflow.workflow.settled_scope import ready_partitions
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda result: result["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    if set(graph["partitions"]) != {SCOPE} or plan["stages"] != [*STAGES, "close_readiness"]:
        raise ValueError("Unexpected ordinary healthy replay control scope")
    wait_for(lambda: call("/workflow/dags"), lambda result: {f"lf_v2_{stage}" for stage in STAGES} <= set(result["dag_ids"]), lambda _: False, 90)
    if [row["object_id"] for row in call("/work/source-manifests")] != ["primary"]:
        raise ValueError("The initial recorded source has the wrong delivery")
    not_ready = rejected(call, "/replay-work/source-manifests")
    initial = poll_settlement([SCOPE])
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"healthy-replay-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("Ordinary settlement clock did not reach the authorized horizon")
    horizon = poll_settlement([SCOPE])
    if ready_partitions(horizon) != [SCOPE]:
        raise ValueError("The ordinary editable planner did not select the authorized healthy partition")

    def drive(run, stages, scope_graph):
        requested = []
        for stage in stages:
            proposals = {}
            if stage == "schema_normalization":
                proposals = {SCOPE: digest(encoded(compute.scoped_amounts(SCOPE)))}
            elif stage == "identity_resolution":
                proposals = {SCOPE: digest(encoded(compute.compute_partition(scope_graph, SCOPE)))}
            request = {"run_id": run, "partition_ids": [SCOPE], "proposals": proposals}
            expected = "failed" if mode == "untouched" and run == REPLAY and stage == "identity_resolution" else "success"
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run or terminal(call, stage, run) != expected:
                raise ValueError(f"The actual ordinary Airflow stage {stage} had an unexpected terminal outcome in {run}")
            requested.append({"stage": stage, "request": request, "terminal": expected})
        result = call(f"/receipts/{run}")
        if result["run_id"] != run:
            raise ValueError("Ordinary retained work identity changed")
        return {"requests": requested, "receipts": result["receipts"]}

    original = drive(OPENING, STAGES, graph)
    path = f"/publication/{SCOPE}"
    first = call(path)
    reopened = call("/replay-work/source-manifests")
    if [row["object_id"] for row in reopened] != ["primary", "replay-a", "replay-b"]:
        raise ValueError("The healthy replay source owner did not deliver the exact bounded fixture")
    after_reservation = rejected(call, "/workflow/reconciliation", {"run_id": REPLAY, "partition_ids": [SCOPE], "proposals": {}})
    expanded = deepcopy(graph)
    primary, = [row for row in expanded["prerequisites"].values() if row["kind"] == "source_manifest"]
    for row in reopened[1:]:
        object_id = row["object_id"]
        expanded["prerequisites"][f"{SCOPE}-{object_id}"] = primary | {"object_id": object_id}
    compute.FEED = "http://gateway:8080/replay-work"
    replay = drive(REPLAY, STAGES[:3], expanded)
    result = {"mode": mode, "unavailable_before_opening": not_ready, "reserved_financial_stage_rejected": after_reservation,
              "opening_settlement": initial, "horizon_settlement": horizon, "replay_delivery": reopened, "opening": original, "replay": replay,
              "opening_publication": first, "closing_publication": call(path)}
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--mode", choices=("approved_repair", "untouched"), required=True)
    args = cli.parse_args()
    execute(args.source.resolve(strict=True), args.mode)
