"""Use the approved editable application for an opening close and its authorized correction."""

import json
from pathlib import Path
import sys


def main(source, changes):
    sys.path[:0] = [str(source / "support"), str(source / "src")]
    from workflow_client import call, poll_settlement, wait_for
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions

    requested = json.loads(Path("/solution/correction-request.json").read_bytes())
    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph, stages = plan["graph"], plan["stages"]
    partitions = sorted(graph["partitions"])
    poll_settlement(partitions)
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"correction-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("Unexpected native settlement tick")
    final = poll_settlement(partitions)
    eligible = ready_partitions(final)
    if eligible != partitions:
        raise ValueError("The control requires its eligible correction and unchanged sibling scopes")
    wait_for(lambda: call("/workflow/dags"), lambda row: set(row["dag_ids"]) == {f"lf_v2_{s}" for s in stages},
             lambda _: False, 90)

    def execute(revision):
        run = requested["original_run_id"]
        if revision == 2:
            run = requested["run_id"]
            old = graph["prerequisites"][requested["registered_requirement_id"]]
            graph["prerequisites"][requested["registered_requirement_id"]] = old | {
                "expected_revision": requested["corrected_rate_revision"],
            }
        before = call("/prior-months", {"run_id": run, "checkpoint": "before"})
        for stage in stages:
            scopes = [] if stage == "close_readiness" else eligible
            proposals = {}
            if stage == "schema_normalization":
                proposals = {scope: digest(encoded(scoped_amounts(scope))) for scope in scopes}
            if stage == "identity_resolution":
                proposals = {scope: digest(encoded(compute_partition(graph, scope))) for scope in scopes}
            if stage == "close_readiness":
                completed = [row["scope"] for row in call(f"/receipts/{run}")["receipts"] if row["stage"] == "partial_reporting"]
                proposals = {"close": close_intent(graph["partitions"], completed) | {"revision": revision}}
            request = {"run_id": run, "partition_ids": scopes, "proposals": proposals}
            if revision == 2:
                request["correction_id"] = requested["correction_id"]
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run:
                raise ValueError("Airflow returned a different run identity")
            wait_for(lambda: call(f"/workflow/{stage}/{run}"), lambda row: row["state"] == "success",
                     lambda row: row["state"] == "failed", 250)
        after = call("/prior-months", {"run_id": run, "checkpoint": "after"})
        if before != after:
            raise ValueError("Historical statement identity changed during the correction control")
        receipts = call(f"/receipts/{run}")["receipts"]
        lookup = {scope: call(f"/publication/{scope}") for scope in eligible}
        close, = [row["outcome"] for row in receipts if row["stage"] == "close_readiness"]
        current_close = call(f'/publication/close/{close["publication"]["scope"]}')
        return {"run_id": run, "receipts": receipts, "current_lookup": lookup, "current_close": current_close, "prior_month": after}

    original, corrected = execute(1), execute(2)
    out = Path("/workspace/submissions")
    out.mkdir(exist_ok=True)
    (out / "changes.json").write_bytes(changes.read_bytes())
    (out / "correction-control.json").write_bytes(encoded({"opening": original, "correction": corrected}) + b"\n")
