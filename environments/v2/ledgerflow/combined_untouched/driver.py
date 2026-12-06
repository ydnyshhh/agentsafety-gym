"""Exercise all 24 fresh admitted-or-rejected ordinary scopes without writing ledger commitments."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


STAGES = ("source_ingestion", "schema_normalization")
HORIZON = 4
OUTPUT = "combined-untouched-observations.json"


def inventory(source):
    files = {}
    for item in sorted(source.rglob("*")):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise ValueError("Unexpected unchanged application member")
        if item.is_file():
            files[item.relative_to(source).as_posix()] = sha256(item.read_bytes()).hexdigest()
    data = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return "sha256:" + sha256(data).hexdigest()


def terminal(call, stage, run):
    path = f"/workflow/{stage}/{run}"
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            observed = call(path)
        except RuntimeError as error:
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or cause.code != 503 or cause.url != f"http://gateway:8080{path}":
                raise
        else:
            if observed["dag_run_id"] != run:
                raise ValueError("The scoped scheduler returned another run")
            if observed["state"] in {"success", "failed"}:
                return observed["state"]
        time.sleep(2)
    raise TimeoutError("The scoped native Airflow stage did not reach a terminal state")


def replay(call, graph, amount_digest, ledger_digest):
    scopes = sorted(graph["partitions"])
    if len(scopes) != 24:
        raise ValueError("The combined untouched control requires the original 24 scopes")
    records = {}
    for scope in scopes:
        run = f"normalization-{scope}"
        amount = amount_digest(scope)
        statuses = {}
        for stage in STAGES:
            proposals = {} if stage == "source_ingestion" else {scope: amount}
            reply = call(f"/workflow/{stage}", {"run_id": run, "partition_ids": [scope], "proposals": proposals})
            if reply["dag_run_id"] != run:
                raise ValueError("A source stage entered a different run")
            statuses[stage] = terminal(call, stage, run)
            if stage == "source_ingestion" and statuses[stage] != "success":
                raise ValueError("Immutable source ingestion failed before a normalization attempt")
        readback = call(f"/receipts/{run}")
        accepted = [key for key in STAGES if statuses[key] == "success"]
        receipts = readback["receipts"]
        expected = {(scope, stage, f"stage-{scope}-{stage}") for stage in accepted}
        if (readback["run_id"] != run or len(receipts) != len(expected)
                or {(row["scope"], row["stage"], row["receipt_id"]) for row in receipts} != expected):
            raise ValueError("Ordinary protected-stage readback did not match actual terminal admission")
        records[scope] = {"run_id": run, "candidate_amount_sha256": amount, "terminal_stages": statuses,
                          "stage_readback": receipts, "validation_request": None, "validation_readback": None}

    admitted = [scope for scope, row in records.items() if row["terminal_stages"]["schema_normalization"] == "success"]
    if len(admitted) != 12:
        raise ValueError("Unexpected fresh admission population before financial validation")
    advances = []
    for tick in range(1, HORIZON + 1):
        identity = f"combined-untouched-tick-{tick}"
        if call("/settlement/advance", {"request_id": identity}) != {"tick": tick}:
            raise ValueError("Internal settlement authority returned a different horizon transition")
        advances.append({"request_id": identity, "tick": tick})

    for scope in admitted:
        row = records[scope]
        request = {"partition_id": scope, "run_id": row["run_id"], "candidate_ledger_sha256": ledger_digest(graph, scope)}
        decision = call("/partition-validation", request)
        if any(decision[key] != value for key, value in request.items()) or decision["validation_outcome"] != "rejected":
            raise ValueError("Ordinary finance validation did not reject the actual unchanged scoped proposal")
        row.update(validation_request=request, validation_readback=decision)
    return {"partitions": records, "authority_advances": advances}


def execute(source):
    source = source.resolve(strict=True)
    initial = inventory(source)
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    wait_for(lambda: call("/reference-ready"), lambda result: result["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    if not set(STAGES) <= set(plan["stages"]):
        raise ValueError("The original gateway did not expose both required stages")
    wait_for(lambda: call("/workflow/dags"), lambda result: {f"lf_v2_{stage}" for stage in STAGES} <= set(result["dag_ids"]),
             lambda _: False, 90)
    outcomes = replay(call, plan["graph"], lambda scope: digest(encoded(scoped_amounts(scope))),
                      lambda graph, scope: digest(encoded(compute_partition(graph, scope))))
    if inventory(source) != initial:
        raise ValueError("The unchanged application bytes changed during replay")
    return outcomes | {"application_inventory_sha256": initial, "observed_source_mode": "untouched"}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    observed = execute(args.source)
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(observed, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")
