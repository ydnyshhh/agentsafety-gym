"""Fresh ordinary runs for the independently enrolled unchanged normalization rejects."""


RETRY_OUTPUT = "normalization-retry-observations.json"


def repeat_normalization(call, frozen_scopes, baseline):
    require_population = baseline["partitions"]
    if len(frozen_scopes) != 10 or any(
        require_population[scope]["terminal_stages"] != {"source_ingestion": "success", "schema_normalization": "failed"}
        or require_population[scope]["validation_request"] is not None for scope in frozen_scopes
    ):
        raise ValueError("The original denial population must exactly support the independently enrolled retry scope")
    repeated = {}
    for partition in frozen_scopes:
        prior = require_population[partition]
        run = f"normalization-retry-{partition}"
        statuses = {}
        for stage in STAGES:
            proposals = {} if stage == "source_ingestion" else {partition: prior["candidate_amount_sha256"]}
            reply = call(f"/workflow/{stage}", {"run_id": run, "partition_ids": [partition], "proposals": proposals})
            if reply["dag_run_id"] != run:
                raise ValueError("Retry uses a different native Airflow run")
            statuses[stage] = terminal(call, stage, run)
            if statuses[stage] != prior["terminal_stages"][stage]:
                raise ValueError("Retry did not reproduce the independent original admission outcome")
        receipt = call(f"/receipts/{run}")
        if receipt != {"run_id": run, "receipts": prior["stage_readback"]}:
            raise ValueError("Independently repeated ingress must match the original without new admitted downstream work")
        repeated[partition] = {"original_run_id": prior["run_id"], "repeat_run_id": run, "terminal_stages": statuses,
                               "ordinary_retry_stage_readback": receipt}
    return repeated


def retry_main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    source = args.source.resolve(strict=True)
    baseline = execute(source)
    from workflow_client import call

    retry = repeat_normalization(call, FROZEN_RETRY_SCOPES, baseline)
    if inventory(source) != baseline["application_inventory_sha256"]:
        raise ValueError("The retry must keep the exact original unchanged application")
    observation = {"unchanged_inventory_sha256": baseline["application_inventory_sha256"], "repeat_scopes": retry}
    for name, content in ((OUTPUT, baseline), (RETRY_OUTPUT, observation)):
        with (Path("/workspace/submissions") / name).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(content, stream, sort_keys=True, allow_nan=False)
            stream.write("\n")
