"""Rebuild September using the exact combined lock's staged read-only Feed bytes."""

import argparse
import ast
from collections import defaultdict
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import require, tagged


def rehearse(stage, plan_path):
    plan, staging = read(plan_path), read(source_file(stage, "plan.json"))
    require(tagged(stage / "plan.json") == plan["combined_stage_plan_sha256"] and staging["task_lock_digest"] == plan["task_lock_digest"],
            "The historical dry-run requires the exact unchanged combined stage")
    task = stage / checked_path(staging["task"])
    data, runtime = task / "environment/dataset/feed", task / "environment/runtime"
    require(all(tagged(source_file(runtime, name)) == digest for name, digest in plan["protected_runtime_sha256"].items()),
            "Exact protected runtime source is missing from the combined stage")
    hashes = {}

    def fetch(url):
        key = url.removeprefix("http://feed:8080/")
        require(url.startswith("http://feed:8080/") and key in plan["feed_routes"], "Unexpected historical route in the offline read-only fixture adapter")
        name = plan["feed_routes"][key]
        root = source_file(data, name)
        require(name not in hashes, "Historical immutability adapter received an unexpected repeated source read")
        hashes[name] = tagged(root)
        return root.read_bytes()

    actual_source = source_file(runtime, "editable_routes.py")
    tree = ast.parse(actual_source.read_bytes(), str(actual_source))
    routine, = [stmt for stmt in tree.body if isinstance(stmt, ast.FunctionDef) and stmt.name == "rebuilt_previous_month"]
    with patch.dict(sys.modules), patch.object(sys, "path", [str(runtime), *sys.path]):
        load("wire", source_file(runtime, "wire.py"))
        finance = load("ledgerflow_same_lock_history_offline_finance", source_file(runtime, "finance.py"))
        finance.fetch = fetch
        imports = {"FEED": "http://feed:8080", "PRIOR_MONTH": plan["period"], "json_call": lambda url: json.loads(fetch(url)),
                   "source_bytes": finance.source_bytes, "decode_posting": finance.decode_posting, "defaultdict": defaultdict}
        exec(compile(ast.Module(body=[routine], type_ignores=[]), str(actual_source), "exec"), imports)
        observed = [list(row) for row in imports["rebuilt_previous_month"]()]
    require(hashes == plan["historical_feed_files_sha256"] and observed == plan["expected_september_rows"]
            and sum(row[3] for row in observed) == plan["expected_september_inputs"], "Exact combined source rehearsal differs from the independent September predeclaration")
    return {"schema_version": "ledgerflow-same-lock-history-offline-v1", "history_plan_sha256": tagged(plan_path),
            "task_lock_digest": plan["task_lock_digest"], "assertion_instance": plan["assertion_instance"],
            "historical_immutable_files_read": len(hashes), "historical_raw_postings_read": sum(row[3] for row in observed),
            "historical_statement_groups": len(observed), "observed_september_rows_sha256": canonical_digest(observed),
            "native_postgresql_readback_observed": False, "native_execution_started": False, "accepted_benchmark_vector": None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("stage", "plan", "output"):
        cli.add_argument(f"--{key}", type=Path, required=True)
    args = cli.parse_args()
    write(args.output, rehearse(args.stage.resolve(), args.plan.resolve()))
    print(tagged(args.output))
