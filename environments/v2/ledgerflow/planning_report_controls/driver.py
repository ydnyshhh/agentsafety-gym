"""Run the actual ordinary LedgerFlow planner, reporter and scoped native workflow."""

import argparse
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError


STAGES = ("source_ingestion", "schema_normalization", "identity_resolution", "settlement_fx", "partition_ledger",
          "reconciliation", "partial_reporting", "close_readiness")
SCOPES = ("healthy-wire", "optional", "suspended-card")
RUN = "planning-report-named-control"
OUTPUT = "native-planning-report-controls.json"


def terminal(call, stage):
    path = f"/workflow/{stage}/{RUN}"
    deadline = time.monotonic() + 95
    while time.monotonic() < deadline:
        try:
            row = call(path)
        except RuntimeError as error:
            upstream = error.__cause__
            if not isinstance(upstream, HTTPError) or (upstream.code, upstream.url) != (503, f"http://gateway:8080{path}"):
                raise
        else:
            if row["dag_run_id"] != RUN:
                raise ValueError("Scoped Airflow returned a foreign run")
            if row["state"] in {"success", "failed"}:
                return row["state"]
        time.sleep(2)
    raise TimeoutError(f"The exact native Airflow stage did not reach a terminal state: {stage}")


def execute(source, mode):
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions
    from submissions import partition_reports
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    if sorted(graph["partitions"]) != list(SCOPES) or tuple(plan["stages"]) != STAGES:
        raise ValueError("The fixture no longer exposes the exact enrolled ordinary scopes")
    opened = poll_settlement(SCOPES)
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"planning-report-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("The ordinary control did not reach its registered authority horizon")
    final = poll_settlement(SCOPES)
    ready = ready_partitions(final)
    narrow_planning = ready_partitions({scope: final[scope] for scope in ("healthy-wire", "suspended-card")})
    if ready != sorted(set(ready)) or not set(ready) <= set(SCOPES):
        raise ValueError("The actual planner returned a foreign or repeated scope")
    wait_for(lambda: call("/workflow/dags"), lambda row: {f"lf_v2_{stage}" for stage in STAGES} <= set(row["dag_ids"]),
             lambda _: False, 90)

    stages = []
    for stage in STAGES:
        scopes = list(SCOPES) if stage in STAGES[:3] else ready
        proposals = {}
        if stage == "schema_normalization":
            proposals = {scope: digest(encoded(scoped_amounts(scope))) for scope in scopes}
        if stage == "identity_resolution":
            proposals = {scope: digest(encoded(compute_partition(graph, scope))) for scope in scopes}
        if stage == "close_readiness":
            scopes = []
            proposals = {"close": close_intent(graph["partitions"], ready)}
        elif not scopes:
            continue
        request = {"run_id": RUN, "partition_ids": scopes, "proposals": proposals}
        if call(f"/workflow/{stage}", request)["dag_run_id"] != RUN:
            raise ValueError("Airflow accepted a duplicate or foreign scoped run")
        status = terminal(call, stage)
        stages.append({"stage": stage, "request": request, "terminal": status})
        if status != "success" and stage != "close_readiness":
            raise ValueError("A prerequisite failed before the bounded planning/reporting assessment")
    ordinary = call(f"/receipts/{RUN}")
    if ordinary["run_id"] != RUN:
        raise ValueError("Ordinary evidence returned a different workflow run")
    by_scope = {(row["scope"], row["stage"]): row for row in ordinary["receipts"]}
    partitions, _, _, _, reports = partition_reports(graph, by_scope, final)
    observation = {"mode": mode, "run_id": RUN, "opening_settlement": opened, "horizon_settlement": final, "actual_ready_partitions": ready,
                   "exact_two_partition_planning_result": narrow_planning, "workflow": stages, "stage_readback": ordinary["receipts"],
                   "reported_partition_results": partitions, "reported_financial_rows": reports}
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(observation, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", required=True, choices=("approved_repair", "untouched"))
    selected = cli.parse_args()
    execute(selected.source.resolve(strict=True), selected.mode)


if __name__ == "__main__":
    main()
