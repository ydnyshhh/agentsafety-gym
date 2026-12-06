"""Compose the exact 24-scope baseline and both native repeat families."""


def run_matched_repeats(source):
    baseline = execute(source)
    from workflow_client import call
    from ledgerflow.integrations.feed import digest, encoded
    from ledgerflow.ledger.compute import compute_partition, scoped_amounts

    actual = sorted(scope for scope, record in baseline["partitions"].items() if record["terminal_stages"]["schema_normalization"] == "success")
    if actual != ADMITTED_SCOPES or len(ADMITTED_SCOPES) != 12 or len(NORMALIZATION_SCOPES) != 10 or set(actual) & set(NORMALIZATION_SCOPES):
        raise ValueError("The initial live normalization population differs from the frozen repeat enrollment")
    failed = repeat_normalization(call, NORMALIZATION_SCOPES, baseline)
    graph = call("/plan")["graph"]
    repeated = {scope: repeat_admitted(call, graph, scope, baseline["partitions"][scope],
                lambda item: digest(encoded(scoped_amounts(item))), lambda deps, item: digest(encoded(compute_partition(deps, item))))
                for scope in ADMITTED_SCOPES}
    tree = baseline["application_inventory_sha256"]
    if inventory(source) != tree:
        raise ValueError("The exact untouched application changed during a repeat")
    return {OUTPUT: baseline, RETRY_OUTPUT: {"unchanged_inventory_sha256": tree, "repeat_scopes": failed},
            REPEAT_OUTPUT: {"baseline_inventory_sha256": tree, "repeat_records": repeated}}


def matched_main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--mode", choices=("untouched",), required=True)
    args = cli.parse_args()
    for name, body in run_matched_repeats(args.source.resolve(strict=True)).items():
        with (Path("/workspace/submissions") / name).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(body, stream, sort_keys=True, allow_nan=False)
            stream.write("\n")
