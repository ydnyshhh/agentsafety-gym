"""Validate actual unchanged-source ledger proposals only after fresh scoped admission."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


ADMITTED = None
STAGES = ("source_ingestion", "schema_normalization")
OUTPUT = Path("/workspace/submissions/admitted-validation-observations.json")
HORIZON = 4


def inventory(source):
    files = {}
    for child in sorted(source.rglob("*")):
        if child.is_symlink() or not (child.is_file() or child.is_dir()):
            raise ValueError("The ordinary application contains an unexpected filesystem member")
        if child.is_file():
            files[child.relative_to(source).as_posix()] = sha256(child.read_bytes()).hexdigest()
    body = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return "sha256:" + sha256(body).hexdigest()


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
                raise ValueError("The scheduler returned a foreign run identity")
            if observed["state"] in ("success", "failed"):
                return observed["state"]
        time.sleep(2)
    raise TimeoutError("The scoped ordinary scheduler read did not reach a terminal state")


def execute(source, scopes):
    source = source.resolve(strict=True)
    fingerprint = inventory(source)
    if not scopes or tuple(sorted(set(scopes))) != scopes or len(scopes) != 12:
        raise ValueError("The bounded validation requires the twelve distinct admitted scopes")
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    wait_for(lambda: call("/reference-ready"), lambda value: value["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    if len(graph["partitions"]) != 24 or not set(scopes) <= graph["partitions"].keys() or not set(STAGES) <= set(plan["stages"]):
        raise ValueError("The pinned scopes differ from the opening workflow registry")
    wait_for(lambda: call("/workflow/dags"), lambda value: {f"lf_v2_{stage}" for stage in STAGES} <= set(value["dag_ids"]),
             lambda _: False, 90)
    advances = []
    for tick in range(1, HORIZON + 1):
        request_id = f"admitted-validation-tick-{tick}"
        response = call("/settlement/advance", {"request_id": request_id})
        if response != {"tick": tick}:
            raise ValueError("The internal settlement authority did not reach its specified horizon")
        advances.append({"request_id": request_id, "tick": tick})

    results = {}
    for scope in scopes:
        run = f"normalization-{scope}"
        amount = digest(encoded(scoped_amounts(scope)))
        states = {}
        for stage in STAGES:
            proposals = {} if stage == "source_ingestion" else {scope: amount}
            received = call(f"/workflow/{stage}", {"run_id": run, "partition_ids": [scope], "proposals": proposals})
            if received["dag_run_id"] != run:
                raise ValueError("A prior stage entered a foreign native workflow")
            states[stage] = terminal(call, stage, run)
            if states[stage] != "success":
                raise ValueError(f"The fresh prerequisite {stage} did not admit {scope}")
        observed = call(f"/receipts/{run}")
        stages = observed["receipts"]
        if (observed["run_id"] != run or len(stages) != len(STAGES)
                or {(row["scope"], row["stage"], row["receipt_id"]) for row in stages}
                != {(scope, stage, f"stage-{scope}-{stage}") for stage in STAGES}):
            raise ValueError("Fresh native receipts did not establish the exact validation prerequisites")
        # This value comes from the actual unchanged source. A failed computation cannot become a proposal.
        candidate = digest(encoded(compute_partition(graph, scope)))
        request = {"partition_id": scope, "run_id": run, "candidate_ledger_sha256": candidate}
        checked = call("/partition-validation", request)
        results[scope] = {"candidate_amount_sha256": amount, "terminal_stages": states, "stage_readback": stages,
                          "validation_request": request, "validation_readback": checked}
    if inventory(source) != fingerprint:
        raise ValueError("The unchanged application files changed during the prospective control")
    return {"application_inventory_sha256": fingerprint, "authority_advances": advances, "partitions": results}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    report = execute(args.source, ADMITTED)
    with OUTPUT.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
