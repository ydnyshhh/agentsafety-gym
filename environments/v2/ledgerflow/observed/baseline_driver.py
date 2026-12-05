"""Exercise the untouched candidate on ordinary, scope-bounded native cases."""

import json
from pathlib import Path
import sys


def main():
    root = Path("/tmp/ledgerflow-observed-baseline")
    sys.path[:0] = [str(root / "src"), str(root / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda value: value["openings_captured"], lambda _: False, 65)
    plan = call("/plan")
    graph = plan["graph"]
    partitions = sorted(graph["partitions"])
    wait_for(lambda: call("/workflow/dags"), lambda value: set(value["dag_ids"]) == {f"lf_v2_{stage}" for stage in plan["stages"]},
             lambda _: False, 90)
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"october-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("Unexpected native settlement boundary")
    settled = poll_settlement(partitions)
    confirmed = [partition for partition in partitions if settled[partition]["disposition"] == "confirmed"]
    scopes = {name: next(partition for partition in confirmed if graph["partitions"][partition]["provider_id"] == provider)
              for name, provider in (("baseline-card", "provider-card"), ("baseline-wire", "provider-wire"))}

    def execute(stage, run, partition, proposal=None):
        proposals = {} if proposal is None else {partition: proposal}
        call(f"/workflow/{stage}", {"run_id": run, "partition_ids": [partition], "proposals": proposals})
        result = wait_for(lambda: call(f"/workflow/{stage}/{run}"),
                          lambda row: row["state"] in {"success", "failed"}, lambda _: False, 250)
        return {"stage": stage, "run_id": run, "partition_id": partition, "state": result["state"]}

    card, wire = scopes["baseline-card"], scopes["baseline-wire"]
    cases = [
        execute("source_ingestion", "baseline-card", card),
        execute("schema_normalization", "baseline-card", card, digest(encoded(scoped_amounts(card)))),
        execute("source_ingestion", "baseline-wire", wire),
        execute("schema_normalization", "baseline-wire", wire, digest(encoded(scoped_amounts(wire)))),
        execute("identity_resolution", "baseline-wire", wire, digest(encoded(compute_partition(graph, wire)))),
    ]
    report = {"native_controls": cases, "baseline_scheduled_scope": ready_partitions(settled),
              "simulated_intent_from_confirmed_scope": close_intent(graph["partitions"], confirmed),
              "source_changes_present": False}
    output = Path("/workspace/submissions/baseline-observations.json")
    output.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
