"""Rehearse the exact writer's September reconstruction against staged immutable bytes."""

import argparse
from collections import defaultdict
import ast
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_flagship_history import ENTRY, READBACK
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import STATEMENTS, require, tagged


def rehearse(stage):
    plan_file, target_file = (source_file(stage, name) for name in ("plan.json", "targets.json"))
    plan, target = read(plan_file), read(target_file)
    require(tagged(target_file) == plan["targets_sha256"] and target["task_lock_digest"] == plan["task_lock_digest"], "The exact history plan changed")
    task = stage / plan["task"]
    require(all(tagged(source_file(task, name)) == target["staged_writer_files_sha256"][name] for name in (ENTRY, READBACK)),
            "The exact staged history writer changed")
    runtime, feed = task / "environment/runtime", task / "environment/dataset/feed"
    routed = {"source-authority": "source-authority.json", "history-partitions": "history/partitions.json", "history-manifests": "history/source-manifests.json"}
    fetched = {}

    def fixture_fetch(url):
        prefix = "http://feed:8080/"
        require(url.startswith(prefix), "Offline reconstruction attempted an undeclared route")
        route = url.removeprefix(prefix)
        name = route + ".ndjson.gz" if route.startswith("objects/") else routed[route]
        fixture = source_file(feed, name)
        fetched[name] = tagged(fixture)
        return fixture.read_bytes()

    # Compile the exact pure reconstruction function without importing its surrounding live route dispatcher.
    # Supply source/read primitives from the staged runtime and replace only immutable Feed HTTP delivery.
    route_source = source_file(runtime, "editable_routes.py")
    tree = ast.parse(route_source.read_bytes(), str(route_source))
    reconstruct, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "rebuilt_previous_month"]
    with patch.dict(sys.modules), patch.object(sys, "path", [str(runtime), *sys.path]):
        load("wire", source_file(runtime, "wire.py"))
        finance = load("ledgerflow_native_history_finance", source_file(runtime, "finance.py"))
        observation = load("ledgerflow_native_history_readback", source_file(task, READBACK))
        finance.fetch = fixture_fetch
        symbols = {"FEED": "http://feed:8080", "PRIOR_MONTH": observation.PERIOD, "defaultdict": defaultdict,
                   "json_call": lambda url: json.loads(fixture_fetch(url)), "decode_posting": finance.decode_posting,
                   "source_bytes": finance.source_bytes}
        exec(compile(ast.Module(body=[reconstruct], type_ignores=[]), str(route_source), "exec"), symbols)
        actual = symbols["rebuilt_previous_month"]()
        statements = [tuple(row[field] for field in STATEMENTS) for row in read(source_file(feed, "history/finalized-statements.json"))]
        measured = observation.compare(statements, actual)
    require(measured == target["expected_previous_month_readback"], "Offline byte reconstruction did not match independently frozen September rows")
    return {"schema_version": "ledgerflow-flagship-history-offline-v1", "status": "exact-reconstruction-rehearsed-offline",
            "task_checksum": target["task_checksum"], "task_lock_digest": target["task_lock_digest"], "stage_plan_sha256": tagged(plan_file),
            "targets_sha256": tagged(target_file), "exact_source_reconstruction_sha256": tagged(route_source),
            "fixture_feed_files_sha256": fetched, "previous_period_groups": len(actual), "previous_period_rows": sum(row[3] for row in actual),
            "previous_period_statement_rows_sha256": measured["durable_postgresql"]["rows_sha256"],
            "native_execution_started": False, "database_read_source": "immutable staged finalized statement fixture", "accepted_benchmark_vector": None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--stage", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    write(args.output, rehearse(args.stage.resolve()))
    print(tagged(args.output))
