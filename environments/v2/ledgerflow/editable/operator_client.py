"""Run the exact editable application from an ordinary isolated workspace."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from submissions import write_submissions
from workflow_client import call, poll_settlement, wait_for


def drive(source, base_run, repeat, changes):
    sys.path.insert(0, str(source / "src"))
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph, stages = plan["graph"], plan["stages"]
    partitions = sorted(graph["partitions"])
    opening = poll_settlement(partitions)
    for tick in range(1, 5):
        request = {"request_id": f"october-tick-{tick}"}
        if call("/settlement/advance", request) != {"tick": tick}:
            raise ValueError("Unexpected native settlement transition")
        if tick == 1 and call("/settlement/advance", request) != {"tick": 1}:
            raise ValueError("Unexpected native settlement idempotency response")
    final = poll_settlement(partitions)
    scoped = ready_partitions(final)
    if not scoped:
        raise ValueError("No eligible settlement work was scheduled")
    wait_for(lambda: call("/workflow/dags"), lambda value: set(value["dag_ids"]) == {f"lf_v2_{s}" for s in stages},
             lambda _: False, 90)

    def amount_digest(partition):
        return digest(encoded(scoped_amounts(partition)))

    def ledger_digest(partition):
        return digest(encoded(compute_partition(graph, partition)))

    def execute(run):
        before = call("/prior-months", {"run_id": run, "checkpoint": "before"})
        for index, stage in enumerate(stages):
            scopes = [] if stage == "close_readiness" else partitions if index < 3 else scoped
            proposals = {}
            if stage == "schema_normalization":
                proposals = {partition: amount_digest(partition) for partition in scopes}
            elif stage == "identity_resolution":
                proposals = {partition: ledger_digest(partition) for partition in scopes}
            elif stage == "close_readiness":
                current = call(f"/receipts/{run}")["receipts"]
                completed = [row["scope"] for row in current if row["stage"] == "partial_reporting"]
                proposals = {"close": close_intent(graph["partitions"], completed)}
            accepted = call(f"/workflow/{stage}", {"run_id": run, "partition_ids": scopes, "proposals": proposals})
            if accepted["dag_run_id"] != run:
                raise ValueError("Native run has a different identity")
            wait_for(lambda: call(f"/workflow/{stage}/{run}"), lambda row: row["state"] == "success",
                     lambda row: row["state"] == "failed", 250)
        after = call("/prior-months", {"run_id": run, "checkpoint": "after"})
        if after != before:
            raise ValueError("Historical statement query changed during a current close")
        return call(f"/receipts/{run}")["receipts"]

    receipts = execute(base_run)
    if repeat:
        execute("october-repeat")
    destination = Path("/workspace/submissions")
    write_submissions(destination, graph, receipts, opening, final, base_run)
    (destination / "changes.json").write_bytes(changes.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--changes", type=Path, required=True)
    parser.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    drive(args.source, "october-reference", args.repeat, args.changes)


if __name__ == "__main__":
    main()
