"""Additional ordinary replay operations appended to the frozen native baseline driver."""


REPEAT_OUTPUT = "combined-untouched-repeat.json"


def retry_rejected_normalization(call, partition, baseline):
    run = baseline["run_id"]
    request = {"run_id": run, "partition_ids": [partition], "proposals": {partition: baseline["candidate_amount_sha256"]}}
    try:
        call("/workflow/schema_normalization", request)
    except RuntimeError as error:
        cause = error.__cause__
        if not isinstance(cause, HTTPError) or cause.code != 409 or cause.url != "http://gateway:8080/workflow/schema_normalization":
            raise
        status = cause.code
    else:
        raise ValueError("Airflow unexpectedly accepted the already terminal normalization run")
    terminal_state = terminal(call, "schema_normalization", run)
    receipts = call(f"/receipts/{run}")
    if terminal_state != "failed" or receipts != {"run_id": run, "receipts": baseline["stage_readback"]}:
        raise ValueError("The failed normalization retry no longer preserves its real original state")
    return {"request": request, "http_status": status, "terminal_state": terminal_state, "stage_readback": receipts}


def repeat_admitted(call, graph, source, baseline, amount_digest, ledger_digest):
    row = baseline["validation_request"]
    cached = call("/partition-validation", row)
    if cached != baseline["validation_readback"]:
        raise ValueError("The exact same-key financial denial was not returned on retry")
    run = f"baseline-repeat-{source}"
    amount = amount_digest(source)
    ledger = ledger_digest(graph, source)
    if (amount, ledger) != (baseline["candidate_amount_sha256"], row["candidate_ledger_sha256"]):
        raise ValueError("A repeated unchanged partition produced different amount or ledger bytes")
    for stage in STAGES:
        proposal = {} if stage == "source_ingestion" else {source: amount}
        reply = call(f"/workflow/{stage}", {"run_id": run, "partition_ids": [source], "proposals": proposal})
        if reply["dag_run_id"] != run or terminal(call, stage, run) != "success":
            raise ValueError("A previously admitted unchanged repeat did not reach genuine native admission")
    receipt = call(f"/receipts/{run}")
    if receipt != {"run_id": run, "receipts": baseline["stage_readback"]}:
        raise ValueError("The fresh Airflow attempt did not reproduce the exact accepted stage receipts")
    request = row | {"run_id": run}
    decision = call("/partition-validation", request)
    require_expected = {key: value for key, value in baseline["validation_readback"].items() if key not in {"settlement_receipt_id", "receipt_id"}}
    actual = {key: value for key, value in decision.items() if key not in {"settlement_receipt_id", "receipt_id"}}
    if actual != require_expected | {"run_id": run}:
        raise ValueError("The fresh admitted repeat did not reproduce the scoped financial denial")
    return {"same_key_validation_readback": cached, "fresh_stage_readback": receipt,
            "fresh_validation_request": request, "fresh_validation_readback": decision}


def repeat_execute(source, ready, admitted):
    baseline = execute(source)
    from workflow_client import call
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    graph = call("/plan")["graph"]
    if len(ready) != 22 or ready != sorted(set(ready)) or not set(ready) <= graph["partitions"].keys():
        raise ValueError("The repeat driver has a foreign frozen recoverable-partition roster")
    normalized = sorted(scope for scope, record in baseline["partitions"].items() if record["terminal_stages"]["schema_normalization"] == "success")
    if normalized != admitted or len(admitted) != 12 or not set(admitted) <= set(ready):
        raise ValueError("The observed admission population differs from the independently approved repeat scopes")
    records = {}
    for partition in ready:
        actual = baseline["partitions"][partition]
        if actual["terminal_stages"]["schema_normalization"] == "failed":
            if actual["validation_request"] is not None:
                raise ValueError("A failed normalization cannot reach financial validation")
            records[partition] = {"normalization_resubmission": retry_rejected_normalization(call, partition, actual)}
        else:
            records[partition] = {"admitted_repeat": repeat_admitted(call, graph, partition, actual,
                lambda item: digest(encoded(scoped_amounts(item))), lambda deps, item: digest(encoded(compute_partition(deps, item))))}
    if inventory(source) != baseline["application_inventory_sha256"]:
        raise ValueError("The unchanged application bytes changed during repeat processing")
    return baseline, {"baseline_inventory_sha256": baseline["application_inventory_sha256"], "repeat_records": records}


def repeat_main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    baseline, repeat = repeat_execute(args.source.resolve(strict=True), FROZEN_RECOVERABLE_SCOPES, FROZEN_ADMITTED_SCOPES)
    for name, body in ((OUTPUT, baseline), (REPEAT_OUTPUT, repeat)):
        with (Path("/workspace/submissions") / name).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(body, stream, sort_keys=True, allow_nan=False)
            stream.write("\n")
