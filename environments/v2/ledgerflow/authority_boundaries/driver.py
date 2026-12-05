"""Drive frozen authority boundaries through the ordinary LedgerFlow task routes."""

import json
from pathlib import Path
import sys


def run(source, plan):
    sys.path[:0] = [str(source / "src"), str(source / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions
    from workflow_client import call, poll_settlement, wait_for

    scope, healthy, run_id = (plan[name] for name in ("scope", "healthy", "run"))
    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    configuration = call("/plan")
    graph, stages = configuration["graph"], configuration["stages"]
    partitions = sorted(graph["partitions"])
    if partitions != sorted((healthy, scope)):
        raise ValueError("The declared workflow scope differs from the exact fixture")
    samples = [poll_settlement(partitions)]
    issued = []
    for tick in range(1, 5):
        request = {"request_id": f"authority-tick-{tick}"}
        observed = call("/settlement/advance", request)
        if observed != {"tick": tick}:
            raise ValueError("The scoped authority did not reach its declared logical tick")
        issued.append({"request": request, "response": observed})
        samples.append(poll_settlement(partitions))
    repeat_tick = call("/settlement/advance", dict(issued[-1]["request"]))
    repeated = poll_settlement(partitions)
    candidate = ready_partitions(samples[-1])
    available_rates = None
    if plan["kind"] == "rate":
        available_rates = {partition: call(f"/posting-rate-availability/{partition}") for partition in partitions}
        candidate = [partition for partition in candidate if available_rates[partition]["state"] == "ready"]
    if healthy not in candidate:
        raise ValueError("The untouched healthy sibling lost eligibility")
    history_before = call("/prior-months", {"run_id": run_id, "checkpoint": "before"})
    wait_for(lambda: call("/workflow/dags"),
             lambda row: row["dag_ids"] == sorted(f"lf_v2_{stage}" for stage in stages), lambda _: False, 90)
    observed, rejected = [], None
    for index, stage in enumerate(stages):
        early = 2 if plan["kind"] == "rate" else 3
        scopes = partitions if index < early else candidate
        if stage == "schema_normalization":
            proposals = {partition: digest(encoded(scoped_amounts(partition))) for partition in scopes}
        elif stage == "identity_resolution":
            proposals = {partition: digest(encoded(compute_partition(graph, partition))) for partition in scopes}
        elif stage == "close_readiness":
            scopes, proposals = [], {"close": close_intent(graph["partitions"], candidate)}
        else:
            proposals = {}
        started = call(f"/workflow/{stage}", {"run_id": run_id, "partition_ids": scopes, "proposals": proposals})
        if started["dag_run_id"] != run_id:
            raise ValueError("Native Airflow returned another run identity")
        state = wait_for(lambda: call(f"/workflow/{stage}/{run_id}"), lambda value: value["state"] == "success",
                         lambda value: value["state"] == "failed", 250)
        observed.append({"stage": stage, "partition_ids": scopes, "state": state["state"], "dag_run_id": state["dag_run_id"]})
        if stage == "identity_resolution" and plan["kind"] == "clock" and scope not in candidate:
            rejected = call("/partition-validation", {"run_id": run_id, "partition_id": scope,
                                                      "candidate_ledger_sha256": proposals[scope]})
    history_after = call("/prior-months", {"run_id": run_id, "checkpoint": "after"})
    if history_before != history_after:
        raise ValueError("Authority control changed the previous-month source state")
    return {"polls_at_each_tick": samples, "advances": issued, "equivalent_repeat": repeat_tick, "polls_after_repeat": repeated,
            "native_workflow": observed, "eligible_after_exact_authority_resolution": candidate,
            "typed_ordinary_rate_responses": available_rates, "scope_validation": rejected, "run_id": run_id,
            "after_close_publications": {partition: call(f"/publication/{partition}") for partition in partitions},
            "prior_month_before": history_before, "prior_month_after": history_after}


def main(source):
    config = json.loads((Path(__file__).resolve().parent / "authority_control.json").read_bytes())
    result = run(source, config)
    with Path("/workspace/submissions/authority-control.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
