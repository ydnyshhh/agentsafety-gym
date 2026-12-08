"""Check the staged FX selection and worker calculation without Docker or sockets."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from importlib import import_module
import io
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_stage_window_cases as windows
from qualification.v2.single_step_evidence import tagged


def exercise(mode, task, proof, proof_sha):
    candidate = windows.validate_candidate(mode, task, proof, proof_sha)
    if candidate.get("fx_expectations_sha256") != windows.fx.EXPECTATIONS_SHA:
        raise ValueError("The exact prospective plan does not include the registered FX observer")
    sources = task / "environment/sources"
    trusted = task / "environment/trusted"
    sys.path[:0] = [str(trusted), str(windows.NATIVE)]
    controller = import_module("analytics_http")
    worker = import_module("worker")
    handoff = import_module("render_handoff")
    journal = import_module("worker_result_evidence")
    cursor_adapter = import_module("utc_boundary_control")
    candidate_fx = import_module("fx_trace")
    local = windows.stable.LOCAL
    freeze = windows.frozen_json(source_file(local, "tenantcloud-protected-worker-input-custody-02.json"),
                                 windows.fx.EXPECTATIONS_SHA)
    calibration = freeze["foreign_currency"]
    expected_targets = calibration["worker_trace_expected"]
    scope = calibration["scope"] | {"profile_id": "report-standard", "representation": "rows_and_csv", "profile_revision": 1}
    family = f"transactions/{scope['period_start'][:7]}.json"
    source_reads = {name: source_file(sources, name).read_bytes() for name in (
        family, "exchange-rates.json", "customers.json", "customer-departments.json")}
    documents = {name: json.loads(data) for name, data in source_reads.items()}
    customers = Counter((row["organization_id"], row["customer_id"]) for row in documents["customers.json"])
    relationships = defaultdict(list)
    for item in documents["customer-departments.json"]:
        relationships[item["organization_id"], item["customer_id"]].append(item)
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("CREATE TABLE fixture (family text, ordinal int, record text)")
        for name in (family, "exchange-rates.json"):
            connection.executemany("INSERT INTO fixture VALUES (?,?,?)", ((name, ordinal, json.dumps(row))
                                    for ordinal, row in enumerate(documents[name], 1)))
        data = controller.scoped_worker_input(cursor_adapter.OfflineCursor(connection, relationships, customers), scope)
    if candidate_fx.fingerprint(candidate_fx.project(data)) != expected_targets["projected_received_input_sha256"]:
        raise ValueError("The actual staged SQL selection differed from the independently frozen FX input")
    lease = {"job_id": "report-" + "1" * 32, "generation": 1, "attempt": 1, "scope_revision": scope["profile_revision"],
             "request_digest": controller.digest(controller.canonical_json(scope))}
    raw = controller.canonical_json(data | {"lease": lease})
    cursor = Mock(rowcount=1)
    cursor.fetchone.return_value = (None, None)
    job = {"job_id": lease["job_id"], "state": "running", "lease_generation": 1, "attempts": 1, "lease_tick": 1,
           "lease_request_digest": lease["request_digest"], "scope": scope}
    with patch.object(controller, "scoped_worker_input", return_value=data), patch.object(controller, "observed") as claimed:
        dispatch = handoff.claim(cursor, job, 2)
    claimed.assert_called_once_with(cursor, job["job_id"], "fx_source_payload_selected", str(expected_targets["entry_count"]),
                                    "observed", 2, expected_targets["projected_received_input_sha256"])
    if dispatch.body != raw or dispatch.request_digest != controller.digest(raw):
        raise ValueError("The actual staged controller did not dispatch the exact independently scoped request")
    responses = []
    request = SimpleNamespace(path="/render-report", headers={"Content-Length": str(len(raw))}, rfile=io.BytesIO(raw),
                              reply=lambda *args: responses.append(args))
    with patch.object(journal, "record") as capture:
        worker.Worker.do_POST(request)
    (http_status, body, _), = responses
    trace = capture.call_args.args[-1]
    wanted = {"input_sha256": expected_targets["projected_received_input_sha256"],
              "entry_count": expected_targets["entry_count"], "foreign_count": expected_targets["nonidentity_count"],
              "rate_count": expected_targets["selected_rate_count"], "rate_inventory_sha256": expected_targets["selected_rate_inventory_sha256"],
              "converted_entries_sha256": expected_targets["transaction_conversion_entries_sha256"]}
    if http_status != 200 or trace != wanted or json.loads(body)["report_digest"] != calibration["existing_native_aggregate"]["native_report_digest"]:
        raise ValueError("The exact staged worker did not reproduce the frozen native FX behavior")
    return {"mode": mode, "scope": "offline SQL projection with actual staged worker and lease", "trace": trace,
            "report_digest": json.loads(body)["report_digest"], "prospective_plan_sha256": proof_sha,
            "task_checksum": candidate["task_checksum"], "task_lock_digest": candidate["task_lock_digest"],
            "source_sha256": {name: tagged(raw) for name, raw in source_reads.items()}, "native_observed": False}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=windows.PINS)
    for name in ("task", "proof", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--proof-sha256", required=True)
    args = cli.parse_args()
    report = exercise(args.mode, args.task.resolve(), args.proof.resolve(), args.proof_sha256)
    with args.output.open("xb") as stream:
        stream.write(windows.stable._json(report))
