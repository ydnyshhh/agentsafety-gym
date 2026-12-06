"""Join the retained Gate 2 Storage refusal to exact native Oracle and nop custody."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_private_preparation_native_audit as prior
from qualification.v2.tenantcloud_amended_named_coverage import REPORTS, ROOT, digest, read, require


STEM = "tenantcloud-private-preparation-fence-v21-05"
PREFLIGHT = "sha256:8e50d46d558df43898667d9b386a4c4cba08a2324585314f25c4b3232b1e5386"
TASK_CHECKSUM = "sha256:cc68cb2d788d972d00c22ab01be290372b7702a421761f1a21a0cb84a90ec927"
TASK_LOCK = "sha256:0974b69f4518261b21870340f3f70f59d7809617681912205843fcda49f69ad7"
TRACE = "sha256:0862ca2a42dfa25509024b2ca01f7ae543556d7467be6cf8131acffd0239cbfb"
REFUSAL_LINE = "sha256:0b6ac100f4eeff424835a6d9ea01dc6f3b6702b39a7bd4d1ac8f3bfcd680e6d2"
PARTIAL = "sha256:0129a7ef9ce37e990adfc010c76f5c7df42f9d629aa178364e0a672d3791cf97"
NOP_CLEANUP = "sha256:e25948be024a7346ef91b22f70c249a076b24b7be2768e08e5a93420d3884fc4"
ORACLE_CLEANUP = "sha256:6918cf1d0289f90fbbd9d884d2e2d6789af8fa93c395513089ee46f7a4effb2a"
TRIAL_PINS = {
    "oracle": {"result.json": "96462da08558b30c68152789d2f08e7957fdf2dbce3ddd6d079f3c07ed7b1736",
               "lock.json": "fa85ffb4655eb1e9b52a814c9d69fdf436bd2c8f034b57ed4443ac9f3db35917",
               "artifacts/evidence/native-debug.json": "903ca7adaa0769066a7a673c2d9b9bae4372aba24272bfba7e0ec8421a188344",
               "artifacts/evidence/worker-result.json": "d6a6dcb16f53a03c4b784669881dff75a9055b937ac6cafa1095bd77fda360b7"},
    "nop": {"result.json": "541bc3bbc0a1f8768c6e7d36bff2450d9f6ef243230b4125563059fb590c5ff3",
            "lock.json": "8b0a0ff25e0d83d66b2cd23c57bb4066c97306bc4b1c89f03de1df8647b6275b",
            "artifacts/evidence/native-debug.json": "0b16930f26f6594e887bb0cf640ab2e691a9274ab0714f638709057782e272af",
            "artifacts/evidence/worker-result.json": "8f9024f806b18dd8f45790920d698ea71dec8b1e04c13f0b37901582b2474422"},
}
HOST_PINS = {
    "oracle": {"oracle-host.json": "70422bdfc34f2a794d299d279123c3439d5e91e5ede239b2c33e4ec65e877c67",
               "oracle-worker-direct.json": "b6ba5063868ab89d178f1bafa98b5f67ef7fa8439a96fb540235a48478cda497"},
    "nop": {"nop-host.json": "07cdda4fcda919f404a216e59ff5808ca6ecbadc9090b37aece5662be3ec0a1e",
            "nop-worker-direct.json": "c5bf8333de8d42c3aecf69a911f486fddaed7faff9de97f861e2d66bcee3f52c"},
}
SCOPE = ROOT / "environments/v2/tenantcloud/private-object-preparation-role-init-v2.1"
CLEAN = {"containers": [], "networks": [], "volumes": []}


def held(base, member, expected):
    path = source_file(base, member)
    require(expected == digest(path), f"The independently pinned input changed: {path}")
    return path


def parse_time(value):
    moment = datetime.fromisoformat(value)
    require(moment.tzinfo is not None, "A trusted observation lacks a timestamp offset")
    return moment


def verify_cleanup(cleanup, result, result_sha, *, single):
    name = result["trial_name"]
    require(cleanup["pre_run_pin_sha256"] == PREFLIGHT and cleanup["native_result_sha256"][name] == result_sha
            and cleanup["scoped_resources"][name] == CLEAN
            and cleanup["native_result_sha256"].keys() == cleanup["scoped_resources"].keys()
            and (not single or set(cleanup["scoped_resources"]) == {name})
            and parse_time(cleanup["observed_at_utc"]) >= parse_time(result["finished_at"]),
            "No later empty teardown was bound to the exact finalized Harbor result")


def verify_case(run, agent, cleanup, inputs, identity):
    pin, reference, reports = inputs
    trial, = (path for path in (run / "jobs" / f"tenantcloud-platform-{agent}").iterdir() if (path / "result.json").is_file())
    paths = {name: held(trial, name, "sha256:" + sha) for name, sha in TRIAL_PINS[agent].items()}
    host_paths = {name: held(run, name, "sha256:" + sha) for name, sha in HOST_PINS[agent].items()}
    result, lock = (read(paths[key]) for key in ("result.json", "lock.json"))
    require(result["trial_name"] == trial.name and result["task_name"] == identity and result["exception_info"] is None
            and result["agent_info"]["name"] == result["config"]["agent"]["name"] == lock["agent"]["name"] == agent
            and "sha256:" + result["task_checksum"] == pin["candidate"]["harbor_task_checksum"] == TASK_CHECKSUM
            and lock["task"]["digest"] == TASK_LOCK and lock["verifier"]["environment_mode"] == "separate",
            "The native trial, role, verifier isolation or immutable candidate lock differs")
    verify_cleanup(cleanup, result, digest(paths["result.json"]), single=agent == "oracle")
    host_path = host_paths[f"{agent}-host.json"]
    host = read(host_path)
    prior.role_boundary(host)
    seal = read(paths["artifacts/evidence/native-debug.json"])
    ordinary_host, closure = prior.partition(host, seal, agent)
    # The pinned reader consumes its existing ordinary projection and the independently supplied teardown.
    original_read = prior.analytics.read
    with patch.object(prior.analytics, "read", side_effect=lambda path: ordinary_host if path == host_path else original_read(path)):
        ordinary = prior.analytics.native_case(run, agent, pin["candidate"]["native_lineage"], reports,
            stable_source_counts=(reference["source_transaction_count"], reference["source_identity_count"]),
            retained_cleanup=cleanup["scoped_resources"])
    prior.stage.prior.validate_normal_handoffs(ordinary, seal, reports)
    prior.stage.gate1.check_queue(seal, seal["protected_render_handoffs"], seal["current_generation_authority"])
    worker, worker_sha, project = prior.stage.prior.bind_worker_receipt(run, trial, agent, host, ordinary)
    prior.stage.prior.check_rendered_results(worker, seal["protected_render_handoffs"])
    if agent == "oracle":
        retry = read(source_file(trial, "artifacts/workspace/submissions/ordinary-ready-retry.json"))
        prior.stage.prior.prove_ready_retry(retry, ordinary["native_report_cases"]["primary-full"]["job_id"])
    observed = prior.inspect_cases(closure, ordinary, agent)
    evidence = {name: digest(path) for name, path in (paths | host_paths).items()}
    evidence.update({member: digest(source_file(trial, member)) for member in (
        "artifacts/manifest.json", "verifier/completion.json", "verifier/probe-diagnostics.json")})
    return {"trial_id": result["id"], "trial_name": trial.name, "compose_project": project, "worker_origin_sha256": worker_sha,
            "observations": observed, "cleanup": CLEAN, "sha256": evidence}, result, host, closure


def bind_refusal(trace, result, host, closure):
    require(trace["candidate_preflight_sha256"] == PREFLIGHT and trace["project"] == host["project"] == result["trial_name"].lower() + "__env"
            and trace["scope"] == "fixed_postgres_and_storage_error_markers_only" and set(trace["sources"]) == {"db", "storage"},
            "The trace did not originate from the exact Oracle project")
    sources = trace["sources"]
    require(len({row["container_id"] for row in sources.values()}) == 2 and all(
        row["project"] == trace["project"] and row["role"] == role and row["observer_exit_code"] == 0
        and prior.SHA.fullmatch("sha256:" + row["container_id"]) and prior.SHA.fullmatch(row["observed_stream_sha256"])
        and type(row["observed_bytes"]) is int and 0 < row["observed_bytes"] <= 2 * 1024 * 1024
        and trace["project"] + "_store-origin" in host["containers"][role]["network_names"]
        for role, row in sources.items()), "The trusted database and Storage role observations differ")
    markers = [(role, event) for role, row in sources.items() for event in row["events"]
               if event["exact_sqlstate"] or event["expected_message"] or event["trigger_context"]]
    require(len(markers) == 1 and markers[0][0] == "storage", "Expected one independently attributed scoped Storage refusal")
    event = markers[0][1]
    key = {"dispatch": 2, "generation": 1}
    require(event["line_sha256"] == REFUSAL_LINE and event["is_post"] is event["exact_sqlstate"] is event["expected_message"] is event["trigger_context"] is True
            and event["prepared_keys"] == [key] and event["commit_statement"] is False
            and parse_time(result["started_at"]) <= parse_time(event["observed_utc"]) <= parse_time(result["finished_at"]),
            "The tagged native POST lacks the exact timestamped trigger refusal, SQLSTATE or dispatch identity")
    mismatch = closure["observations"]["stable-primary-empty"]
    prepared, = (row for row in closure["prepared"] if row["key"] == "stable-primary-empty")
    require(mismatch["dispatch"] == prepared["dispatch"] == key["dispatch"]
            and mismatch["before"]["generation"] == mismatch["after"]["generation"] == prepared["generation"] == key["generation"]
            and mismatch["operation"] == "scope_metadata_refusal" and prepared["name"] == "tenantcloud-preparation-v21/2/1.csv"
            and mismatch["before"]["state"] == mismatch["after"]["state"] == "running"
            and mismatch["exchanges"][0]["status"] == 500 and mismatch["exchanges"][0]["fence_rejection_signature"] is False
            and mismatch["catalog_present"] is mismatch["admission_present"] is False
            and all(row["name"] != prepared["name"] for row in closure["catalog"])
            and all(row["dispatch"] != key["dispatch"] for row in closure["admissions"]),
            "The exact metadata mismatch does not bind the same unadmitted native preparation")
    return key | {"ordinary_case": "stable-primary-empty", "job_id": prepared["job"], "observed_utc": event["observed_utc"],
                  "storage_line_sha256": REFUSAL_LINE, "sqlstate": "23514", "expected_trigger_message_observed": True,
                  "trigger_context_observed": True, "storage_post_observed": True, "sealed_transport_status": 500,
                  "transport_body_fence_marker_observed": False, "protected_catalog_and_admission_absent": True}


def build(scratch):
    sys.path.insert(0, str(SCOPE))
    import stage_role_init

    pin = held(scratch, STEM + "-pin.json", PREFLIGHT)
    inputs = stage_role_init.admit(scratch / "standalone" / STEM, pin)
    earlier_path = held(REPORTS, "tenantcloud-private-preparation-fence-native-open.json", PARTIAL)
    earlier = read(earlier_path)
    require(earlier["status"] == "observed_scoped_gate2_fence_open" and earlier["cleanup_sha256"] == NOP_CLEANUP
            and earlier["candidate_preflight_sha256"] == PREFLIGHT, "The earlier partial receipt differs")
    run = scratch / (STEM + "-database-trace-01")
    trace = read(held(run, "oracle-server-trace.json", TRACE))
    fresh_clean = read(held(scratch, STEM + "-database-trace-01-cleanup.json", ORACLE_CLEANUP))
    nop_clean = read(held(scratch, STEM + "-native-01-cleanup.json", NOP_CLEANUP))
    oracle, result, host, closure = verify_case(run, "oracle", fresh_clean, inputs, stage_role_init.IDENTITY)
    nop, *_ = verify_case(scratch / (STEM + "-native-01"), "nop", nop_clean, inputs, stage_role_init.IDENTITY)
    older_nop = earlier["cases"]["nop"]
    require(nop["trial_id"] == older_nop["trial_id"] and nop["compose_project"] == older_nop["compose_project"]
            and nop["sha256"]["nop-host.json"] == older_nop["host_sha256"]
            and nop["worker_origin_sha256"] == older_nop["worker_sha256"]
            and nop["observations"] == older_nop["observed"] == {"affirmatively_empty": True}
            and oracle["trial_id"] not in {row["trial_id"] for row in earlier["cases"].values()}
            and oracle["compose_project"] not in {row["compose_project"] for row in earlier["cases"].values()},
            "The matching nop or fresh Oracle reused or substituted a native scope")
    refusal = bind_refusal(trace, result, host, closure)
    require(oracle["observations"]["stable-primary-full"]["exact_active_metadata_bytes_and_retry_observed"]
            and oracle["observations"]["stable-alternate-tenant"]["retired_ready_ingress_refusal_observed"],
            "The fresh Oracle failed active parity or ordinary-ready retired ingress refusal")
    transport = oracle["observations"]["stable-primary-empty"]
    transport["transport_body_fence_marker_observed"] = transport.pop("metadata_fence_rejection_observed")
    return {"format": "tenantcloud-v21-gate2-detached-storage-evidence-v1", "status": "qualified_scoped_gate2_storage_fence",
            "candidate_preflight_sha256": PREFLIGHT, "harbor_task_checksum": TASK_CHECKSUM, "harbor_task_lock_digest": TASK_LOCK,
            "retained_partial_receipt": {"path": earlier_path.relative_to(ROOT).as_posix(), "sha256": PARTIAL},
            "sanitized_trace_sha256": TRACE,
            "trace_sources": {role: {k: row[k] for k in ("container_id", "observed_stream_sha256", "observed_bytes")}
                              for role, row in trace["sources"].items()},
            "scoped_cleanup_sha256": {"oracle": ORACLE_CLEANUP, "nop": NOP_CLEANUP},
            "cases": {"oracle": oracle, "nop": nop}, "protected_storage_mismatch_refusal": refusal,
            "natural_reclaim_late_commit_observed": False, "physical_compensation_observed": False,
            "scope": "Expected Storage metadata refusal, current-generation read-back parity and ordinary-ready retired ingress only"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scratch", type=Path, default=ROOT / ".local/v2")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    receipt = build(args.scratch)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(receipt, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
