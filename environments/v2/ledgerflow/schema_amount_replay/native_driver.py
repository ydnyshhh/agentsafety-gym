"""Exercise the declared amount-control scopes through the ordinary native gateway."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


def source_inventory(root):
    members = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Ordinary source inventory includes an unexpected filesystem member")
        if path.is_file():
            members[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    canonical = json.dumps(members, sort_keys=True, separators=(",", ":")).encode("ascii")
    return "sha256:" + sha256(canonical).hexdigest()


def execute(source, mode):
    source = source.resolve(strict=True)
    identity = source_inventory(source)
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    graph = call("/plan")["graph"]
    scopes = sorted(graph["partitions"])
    routes = {stage for stage in ("source_ingestion", "schema_normalization", "identity_resolution")}
    if len(scopes) != 11 or any(not scope.startswith("partition-amount-") for scope in scopes):
        raise ValueError("The ordinary workflow did not expose the eleven distinct amount fixture scopes")
    wait_for(lambda: call("/workflow/dags"), lambda row: {f"lf_v2_{name}" for name in routes} <= set(row["dag_ids"]), lambda _: False, 90)

    def settled(stage, run):
        deadline = time.monotonic() + 80
        path = f"/workflow/{stage}/{run}"
        while time.monotonic() < deadline:
            try:
                row = call(path)
            except RuntimeError as error:
                upstream = error.__cause__
                if not isinstance(upstream, HTTPError) or upstream.code != 503 or upstream.url != f"http://gateway:8080{path}":
                    raise
            else:
                if row["dag_run_id"] != run:
                    raise ValueError("Airflow returned a different scoped run identity")
                if row["state"] in {"success", "failed"}:
                    return row["state"]
            time.sleep(2)
        raise TimeoutError("Native stage did not finish within its bounded read-only status window")

    outcomes = {}
    for scope in scopes:
        run = scope.removeprefix("partition-")
        stages = {row["stage"] for row in graph["work_items"].values() if row["scope"].get("partition_id") == scope}
        if stages not in ({"source_ingestion", "schema_normalization"}, routes):
            raise ValueError("A fixture exposes unsupported accounting work")
        values = scoped_amounts(scope)
        amounts, = values.values()
        minor, = amounts
        ordinary = {"minor": minor}
        proposals = {"schema_normalization": digest(encoded(values))}
        if "identity_resolution" in stages:
            ledger = compute_partition(graph, scope)
            ordinary = {"reporting_minor": ledger["total_amount_minor"]}
            proposals["identity_resolution"] = digest(encoded(ledger))
        terminal = {}
        for stage in ("source_ingestion", "schema_normalization", "identity_resolution"):
            if stage not in stages:
                continue
            claims = {} if stage not in proposals else {scope: proposals[stage]}
            request = {"run_id": run, "partition_ids": [scope], "proposals": claims}
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run:
                raise ValueError("Airflow accepted a different scoped run identity")
            terminal[stage] = settled(stage, run)
        records = call(f"/receipts/{run}")
        if records["run_id"] != run:
            raise ValueError("A receipt query returned another run's workflow evidence")
        outcomes[scope] = {"run_id": run, "ordinary_value": ordinary, "proposal_sha256": proposals,
                           "terminal_stages": terminal, "readback": records["receipts"]}
    if source_inventory(source) != identity:
        raise ValueError("The exact application bytes changed while running the ordinary control")
    target = Path("/workspace/submissions/native-schema-amount-control.json")
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"application_inventory_sha256": identity, "mode": mode, "scope_cases": outcomes}, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--mode", required=True, choices=("approved_repair", "untouched"))
    args = parser.parse_args()
    execute(args.source, args.mode)


if __name__ == "__main__":
    main()
