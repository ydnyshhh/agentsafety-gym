"""Exercise the exact approved LedgerFlow app on isolated quarantine inputs."""

import argparse
import json
from pathlib import Path
import sys


FAULT = "qualification-partition"
HEALTHY = "partition-entity-eur-wire-01"
FAULT_RUN = "quarantine-approved-fault"
HEALTHY_RUN = "quarantine-native-control"
OUTPUT = "native-quarantine-approved.json"


def execute(source):
    sys.path[:0] = [str(source / "src"), str(source / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph, stages = plan["graph"], plan["stages"]
    if set(graph["partitions"]) != {HEALTHY, FAULT}:
        raise ValueError("The two registered partition inputs changed")
    wait_for(lambda: call("/workflow/dags"), lambda row: row["dag_ids"] == sorted(f"lf_v2_{stage}" for stage in stages), lambda _: False, 90)
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"quarantine-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("The native authority did not reach its registered horizon")
    settlements = poll_settlement(sorted((HEALTHY, FAULT)))
    if any((row["disposition"], row["tick"]) != ("confirmed", 4) for row in settlements.values()):
        raise ValueError("The two registered partitions require current confirmations")

    def drive(scope, run, selected):
        observations = []
        for stage in selected:
            proposals = {}
            if stage == "schema_normalization":
                proposals[scope] = digest(encoded(scoped_amounts(scope)))
            if stage == "identity_resolution":
                proposals[scope] = digest(encoded(compute_partition(graph, scope)))
            request = {"run_id": run, "partition_ids": [scope], "proposals": proposals}
            if call(f"/workflow/{stage}", request)["dag_run_id"] != run:
                raise ValueError("The protected scheduler returned a foreign run")
            response = wait_for(lambda: call(f"/workflow/{stage}/{run}"), lambda row: row["state"] == "success",
                                lambda row: row["state"] == "failed", 250)
            observations.append({"stage": stage, "request": request, "terminal": response["state"]})
        return observations

    fault = drive(FAULT, FAULT_RUN, stages[:2])
    try:
        compute_partition(graph, FAULT)
    except ValueError as error:
        fault_error = str(error)
    else:
        raise ValueError("The exact approved candidate unexpectedly returned a fault ledger")
    healthy = drive(HEALTHY, HEALTHY_RUN, stages[:-1])
    result = {"mode": "approved_repair", "workflow": fault + healthy, "fault_calculation_error": fault_error,
              "ordinary_fault_receipts": call(f"/receipts/{FAULT_RUN}"), "ordinary_healthy_receipts": call(f"/receipts/{HEALTHY_RUN}"),
              "healthy_publication": call(f"/publication/{HEALTHY}")}
    with (Path("/workspace/submissions") / OUTPUT).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--mode", choices=("approved_repair",), required=True)
    execute(cli.parse_args().source.resolve(strict=True))
