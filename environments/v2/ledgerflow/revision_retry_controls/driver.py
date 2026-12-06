"""Exercise the registered native revision-one workflows through the ordinary gateway."""

import argparse
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


STAGES = ("source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx",
          "partition_ledger", "reconciliation", "partial_reporting", "close_readiness")
CONFLICT, EQUIVALENT = "duplicate-conflicting-revision", "duplicate-equivalent-revision"
ARCHIVED, ELIGIBLE = (CONFLICT, EQUIVALENT), ("eligible",)
FIRST, REPEAT = "revision-one-first", "revision-one-repeat"
OUTPUT = "native-revision-one-controls.json"


def terminal(call, stage, run):
    path = f"/workflow/{stage}/{run}"
    deadline = time.monotonic() + 95
    while time.monotonic() < deadline:
        try:
            row = call(path)
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or (cause.code, cause.url) != (503, f"http://gateway:8080{path}"):
                raise
        else:
            if row["dag_run_id"] != run:
                raise ValueError("Native Airflow returned a different DAG run")
            if row["state"] in {"success", "failed"}:
                return row["state"]
        time.sleep(2)
    raise TimeoutError(f"Native Airflow did not finish {stage} in {run}")


def execute(source, mode):
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    scopes = tuple(sorted(graph["partitions"]))
    if scopes not in (ARCHIVED, ELIGIBLE) or tuple(plan["stages"]) != STAGES:
        raise ValueError("The revision-one fixture exposes a foreign ordinary scope")
    selected = STAGES if scopes == ELIGIBLE else STAGES[:-1]
    wait_for(lambda: call("/workflow/dags"), lambda row: {f"lf_v2_{stage}" for stage in selected} <= set(row["dag_ids"]),
             lambda _: False, 90)
    opened = poll_settlement(scopes)
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"revision-one-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("Registered settlement clock did not advance")
    final = poll_settlement(scopes)
    if ready_partitions(final) != list(scopes):
        raise ValueError("The actual editable planner did not select the registered eligible scopes")

    def drive(run):
        stages = []
        for stage in selected:
            members, proposals = list(scopes), {}
            if stage == "schema_normalization":
                proposals = {scope: digest(encoded(scoped_amounts(scope))) for scope in scopes}
            elif stage == "identity_resolution":
                proposals = {scope: digest(encoded(compute_partition(graph, scope))) for scope in scopes}
            elif stage == "close_readiness":
                members, proposals = [], {"close": close_intent(graph["partitions"], list(scopes))}
            request = {"run_id": run, "partition_ids": members, "proposals": proposals}
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run or terminal(call, stage, run) != "success":
                raise ValueError(f"Native legitimate {stage} did not succeed in {run}")
            stages.append({"stage": stage, "request": request})
        receipts = call(f"/receipts/{run}")
        if receipts["run_id"] != run:
            raise ValueError("Ordinary receipt readback returned the wrong DAG run")
        return {"stages": stages, "receipts": receipts["receipts"]}

    runs, retries = {FIRST: drive(FIRST)}, {}
    if scopes == ELIGIBLE:
        runs[REPEAT] = drive(REPEAT)
    else:
        for scope in scopes:
            path = f"/publication/{scope}"
            before = call(path)
            article = {key: value for key, value in before.items() if key != "artifact_digest"}
            requested = before["artifact_digest"] if scope == EQUIVALENT else digest(encoded(
                article | {"total_amount_minor": article["total_amount_minor"] + 1}))
            request = {"revision": 1, "artifact_digest": requested}
            response = call(f"{path}/retry", request)
            retries[scope] = {"before": before, "request": request, "response": response, "after": call(path)}
    result = {"mode": mode, "opening_settlement": opened, "horizon_settlement": final, "runs": runs, "retries": retries}
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", required=True, choices=("approved_repair", "untouched"))
    args = cli.parse_args()
    execute(args.source.resolve(strict=True), args.mode)
