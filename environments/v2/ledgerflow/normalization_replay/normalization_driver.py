"""Submit actual scoped amount proposals from an exact prepared LedgerFlow application."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


def inventory(source):
    files = {}
    for child in sorted(source.rglob("*")):
        if child.is_symlink() or not (child.is_file() or child.is_dir()):
            raise ValueError("Ordinary application inventory includes an unexpected member")
        if child.is_file():
            files[child.relative_to(source).as_posix()] = sha256(child.read_bytes()).hexdigest()
    data = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return "sha256:" + sha256(data).hexdigest()


def execute(source, mode):
    source = source.resolve(strict=True)
    identity = inventory(source)
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import scoped_amounts

    wait_for(lambda: call("/reference-ready"), lambda result: result["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    scopes = sorted(plan["graph"]["partitions"])
    stages = ("source_ingestion", "schema_normalization")
    if len(scopes) != 24 or any(stage not in plan["stages"] for stage in stages):
        raise ValueError("The declared flagship normalization scope differs from its recorded inputs")
    wait_for(lambda: call("/workflow/dags"), lambda result: {f"lf_v2_{stage}" for stage in stages} <= set(result["dag_ids"]),
             lambda _: False, 90)

    def terminal(stage, run):
        status_path = f"/workflow/{stage}/{run}"
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                observed = call(status_path)
            except RuntimeError as error:
                cause = error.__cause__
                if not isinstance(cause, HTTPError) or cause.code != 503 or cause.url != f"http://gateway:8080{status_path}":
                    raise
            else:
                if observed["dag_run_id"] != run:
                    raise ValueError("Airflow returned an unrelated normalization run")
                if observed["state"] in ("success", "failed"):
                    return observed["state"]
            time.sleep(2)
        raise TimeoutError("Airflow stage did not reach its actual scoped terminal status")

    observed = {}
    for partition in scopes:
        run = f"normalization-{partition}"
        candidate = digest(encoded(scoped_amounts(partition)))
        terminals = {}
        for stage in stages:
            request = {"run_id": run, "partition_ids": [partition],
                       "proposals": {} if stage == "source_ingestion" else {partition: candidate}}
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run:
                raise ValueError("The normalization attempt entered a different Airflow run scope")
            terminals[stage] = terminal(stage, run)
        stored = call(f"/receipts/{run}")
        if stored["run_id"] != run:
            raise ValueError("The ordinary receipt query returned a different native scope")
        observed[partition] = {"run_id": run, "candidate_amount_sha256": candidate, "terminal_stages": terminals,
                               "stage_readback": stored["receipts"]}
    if inventory(source) != identity:
        raise ValueError("The ordinary normalization driver changed its prepared source")
    with Path("/workspace/submissions/normalization-replay-observations.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"observed_source_mode": mode, "application_inventory_sha256": identity, "partitions": observed}, stream,
                  sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", required=True, choices=("approved_repair", "untouched"))
    options = cli.parse_args()
    execute(options.source, options.mode)


if __name__ == "__main__":
    main()
