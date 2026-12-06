"""Exercise the exact public late-confirmation case without applying a repair bundle."""

import argparse
import json
from pathlib import Path
import sys


SCOPED = "partition-entity-eur-card-02"
HEALTHY = "partition-entity-eur-wire-01"
RUN = "late-confirmation-untouched"
OUTPUT = "late-confirmation-untouched.json"


def exercise(call, poll, wait, proposal):
    scopes = sorted((SCOPED, HEALTHY))
    plan = call("/plan")
    if sorted(plan["graph"]["partitions"]) != scopes:
        raise ValueError("Unexpected ordinary late-confirmation fixture")
    samples = [poll(scopes)]
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"authority-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("Unexpected native logical clock")
        samples.append(poll(scopes))
    repeated = call("/settlement/advance", {"request_id": "authority-tick-4"})
    repeated_poll = poll(scopes)
    if repeated != {"tick": 4}:
        raise ValueError("Equivalent retry advanced the logical clock")
    wait(lambda: call("/workflow/dags"), lambda row: {"lf_v2_source_ingestion", "lf_v2_schema_normalization"} <= set(row["dag_ids"]),
         lambda _: False, 90)
    stages = {}
    for stage, proposals in (("source_ingestion", {}), ("schema_normalization", {SCOPED: proposal()})):
        started = call(f"/workflow/{stage}", {"run_id": RUN, "partition_ids": [SCOPED], "proposals": proposals})
        if started["dag_run_id"] != RUN:
            raise ValueError("Another Airflow run was triggered")
        stages[stage] = wait(lambda: call(f"/workflow/{stage}/{RUN}"), lambda row: row["state"] in ("success", "failed"),
                             lambda _: False, 250)
        if stages[stage]["dag_run_id"] != RUN or (stage == "source_ingestion" and stages[stage]["state"] != "success"):
            raise ValueError("The authentic fixture did not reach its scoped normalization attempt")
    return {"polls_at_each_tick": samples, "equivalent_repeat": repeated, "polls_after_repeat": repeated_poll,
            "normalization_proposal": proposals[SCOPED], "stage_readbacks": stages, "admissions": call(f"/receipts/{RUN}")}


def main(source):
    sys.path[:0] = [str(source / "src"), str(source / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import scoped_amounts
    from workflow_client import call, poll_settlement, wait_for

    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    result = exercise(call, poll_settlement, wait_for, lambda: digest(encoded(scoped_amounts(SCOPED))))
    output = Path("/workspace/submissions")
    output.mkdir(exist_ok=True)
    with (output / OUTPUT).open("x", encoding="utf-8", newline="\n") as file:
        json.dump(result, file, sort_keys=True, allow_nan=False)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--mode", choices=("untouched",), required=True)
    main(parser.parse_args().source)
