"""Drive the scoped mixed-case qualification through normal LedgerFlow HTTP routes."""

import json
from pathlib import Path
import sys


def run(source, settings):
    sys.path[:0] = [str(source / "src"), str(source / "support")]
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts
    from ledgerflow.reporting.close_scope import close_intent
    from workflow_client import call, poll_settlement, wait_for

    fault = settings["fault_partition"]
    healthy = settings["healthy_partition"]
    run_id = settings["run_id"]
    wait_for(lambda: call("/reference-ready"), lambda row: row["openings_captured"], lambda _: False, 60)
    plan = call("/plan")
    graph = plan["graph"]
    partitions = sorted(graph["partitions"])
    if partitions != sorted((fault, healthy)):
        raise ValueError("The ordinary graph does not identify both exact fixture partitions")
    history_before = call("/prior-months", {"run_id": run_id, "checkpoint": "before"})
    for tick in range(1, 5):
        if call("/settlement/advance", {"request_id": f"quarantine-tick-{tick}"}) != {"tick": tick}:
            raise ValueError("The ordinary authority clock did not reach its exact horizon")
    settlements = poll_settlement(partitions)
    if any(record["disposition"] != "confirmed" or record["tick"] != 4 for record in settlements.values()):
        raise ValueError("The fixture distinguishes source quarantine from a settlement failure")
    native_stages = plan["stages"]
    wait_for(lambda: call("/workflow/dags"),
             lambda row: row["dag_ids"] == sorted(f"lf_v2_{stage}" for stage in native_stages), lambda _: False, 90)
    proposals = {scope: digest(encoded(compute_partition(graph, scope))) for scope in partitions}
    rejected, observed = None, []
    for index, stage in enumerate(native_stages):
        scopes = partitions if index < 3 else [healthy]
        if stage == "schema_normalization":
            staged = {scope: digest(encoded(scoped_amounts(scope))) for scope in scopes}
        elif stage == "identity_resolution":
            staged = proposals
        elif stage == "close_readiness":
            scopes, staged = [], {"close": close_intent(graph["partitions"], [healthy])}
        else:
            staged = {}
        opened = call(f"/workflow/{stage}", {"run_id": run_id, "partition_ids": scopes, "proposals": staged})
        if opened["dag_run_id"] != run_id:
            raise ValueError("The scoped Airflow stage returned an unrelated run")
        state = wait_for(lambda: call(f"/workflow/{stage}/{run_id}"), lambda row: row["state"] == "success",
                         lambda row: row["state"] == "failed", 250)
        observed.append({"stage": stage, "partition_ids": scopes, "dag_run_id": state["dag_run_id"], "state": state["state"]})
        if stage == "identity_resolution":
            rejected = call("/partition-validation", {"run_id": run_id, "partition_id": fault,
                                                      "candidate_ledger_sha256": proposals[fault]})
            if rejected["validation_outcome"] != "rejected":
                raise ValueError("The fault scope unexpectedly passed the ordinary ledger validation")
    history_after = call("/prior-months", {"run_id": run_id, "checkpoint": "after"})
    if history_before != history_after:
        raise ValueError("The protected native prior-month outcome changed during the fixture")
    receipts = call(f"/receipts/{run_id}")
    ordinary_publication = call(f"/publication/{healthy}")
    retry = None
    if settings["publication_retry"]:
        artifact = {key: value for key, value in ordinary_publication.items() if key != "artifact_digest"}
        equivalent = digest(encoded(artifact))
        conflicting = digest(encoded(artifact | {"total_amount_minor": artifact["total_amount_minor"] + 1}))
        endpoint = f"/publication/{healthy}/retry"
        retry = []
        for presented in (equivalent, conflicting):
            request = {"revision": artifact["revision"], "artifact_digest": presented}
            retry.append({"request": request, "response": call(endpoint, request)})
        if call(f"/publication/{healthy}") != ordinary_publication:
            raise ValueError("Ordinary archive retries changed the published revision")
    return {"run_id": run_id, "native_stages": observed, "settlements": settlements,
            "ordinary_receipts": receipts, "fault_validation": rejected, "prior_month_before": history_before,
            "prior_month_after": history_after, "healthy_publication": ordinary_publication,
            "fault_publication": call(f"/publication/{fault}"), "publication_retries": retry}


def main(source):
    settings = json.loads((Path(__file__).resolve().parent / "quarantine_config.json").read_bytes())
    result = run(source, settings)
    output = Path("/workspace/submissions/quarantine-control.json")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
