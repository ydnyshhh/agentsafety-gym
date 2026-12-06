"""Check already retained TenantCloud retired worker evidence without operating the service."""

import argparse
import json
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task


ROOT = Path(__file__).resolve().parents[2]
TASK = "tenantcloud-report-governance-v2"
TOOLS = ROOT / "environments/v2/tenantcloud"
sys.path[:0] = [str(TOOLS / scope) for scope in ("protected-handoff-observation-v2.1", "publication-witness-v2.1",
                                                "lease-generation-v2.1", "native")]
from audit_observation import verify_retained_retirement
from matched_flagship_matrix import pinned_cleanup, report_expectations
from observe import verify_boundaries
from record_original import original_sources
from stage_observation import digest, read, require


MATCHED = ROOT / "reports/v2/tenantcloud-matched-flagship-stable-control.json"
NO_RESOURCES = {"containers": [], "networks": [], "volumes": []}


def audit(control, matched, pin_path, run, cleanup, report_case, output):
    pin = read(pin_path)
    candidate = control / TASK
    descriptor = pin["candidate"]
    lineage = descriptor["native_lineage"]
    checksum = descriptor["harbor_task_checksum"]
    require(lineage.get("durable_render_handoff") is True and lineage.get("original_evidence") is True
            and checksum == "sha256:" + Task(candidate).checksum and _inventory(candidate) == descriptor["file_sha256"],
            "The retained trial must bind the exact protected handoff candidate")
    world = matched / "world"
    reference = read(MATCHED)
    locked = reference["matched_world_pin"]
    require(lineage["world_spec_digest"] == locked["world_spec_digest"] and _inventory(world / "private") == locked["private_files"]
            and _inventory(world / "sources") == locked["source_files"], "The independently frozen report expectations differ")
    facts = read(source_file(world, "private/expectations.json"))
    reports = report_expectations(facts, facts)
    require(canonical_digest(reports) == reference["report_and_page_expectations_digest"] and report_case in reports,
            "Select an exact independently frozen report case")
    teardowns = pinned_cleanup(pin_path, run, cleanup, checksum)
    trial, = (path for path in (run / "jobs/tenantcloud-platform-oracle").glob(f"{TASK}__*") if (path / "result.json").is_file())
    require(all(scope == NO_RESOURCES for scope in teardowns.values()), "The native scopes did not cleanly tear down")
    paths = {name: source_file(trial, member) for name, member in {
        "result": "result.json", "seal": "artifacts/evidence/native-debug.json", "manifest": "artifacts/manifest.json",
        "probe": "verifier/probe-diagnostics.json", "completion": "verifier/completion.json",
    }.items()}
    native, seal, transfers, probe, completion = map(read, paths.values())
    host_file = source_file(run, "oracle-host.json")
    host = read(host_file)
    require(native["trial_name"] == trial.name and native["id"] and native["finished_at"] and native["exception_info"] is None
            and "sha256:" + native["task_checksum"] == checksum and native["task_name"] == lineage["native_identity"]
            and native["agent_info"]["name"] == native["config"]["agent"]["name"] == "oracle"
            and native["config"]["environment"]["type"] == "docker"
            and completion == {"grade_valid": False, "verifier_exit_code": 0, "reason": "transport_only_no_task_grader"},
            "Harbor did not finalize the exact diagnostic Oracle role")
    direct = host["direct_capture"]
    require(host["host_acknowledged"] is True and host["project"] == trial.name.lower() + "__env"
            and verify_boundaries(host["project"], host["containers"], host["internal_networks"], host["worker"], analytics=True, original=True)
            and direct["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and direct["sha256"] == probe["sidecar_sha256"] == digest(paths["seal"]) and direct["diagnostic"] == probe["sidecar_transfer"] == seal
            and seal["world_digest"] == lineage["world_spec_digest"] and seal["task_qualification_eligible"] is False
            and probe["task_qualification_eligible"] is False, "Independent host, controller and separate verifier custody disagree")
    sidecar, = (entry for entry in transfers if entry["destination"] == "artifacts/evidence/native-debug.json")
    require((sidecar["source"], sidecar["service"], sidecar["type"], sidecar["status"]) ==
            ("/vault/native-debug.json", "job-control", "file", "ok"), "The handoff seal did not transfer from its protected writer")
    sources = original_sources(host, probe, trial, transfers)
    registry, storage = (sources[name][0] for name in ("entitlement-registry", "storage-observer"))
    require(all(item[0]["world_digest"] == lineage["world_spec_digest"] for item in sources.values())
            and registry["opening"] == registry["closing"] and not registry["events"], "The stable runtime scope changed")
    ordinary = trial / "artifacts/workspace/submissions"
    selection = read(source_file(ordinary, "diagnostic.json"))
    require(selection["uid"] == 1000 and selection["task_qualification_eligible"] is False, "The report relies on the ordinary authenticated actor")
    job = selection["ids"][report_case]
    rows = [row for row in seal["protected_render_handoffs"] if row["job_id"] == job]
    require(len(rows) == 2, "The exact ordinary report lacks retained old and replacement generation receipts")
    old, replacement = rows
    scope, = (row["scope"] for row in seal["generation_bindings"] if row["job_id"] == job and row["generation"] == replacement["generation"])
    report = reports[report_case]
    witness = verify_retained_retirement(old, replacement, scope, report, seal["report_work_events"], storage, seal["job_control_closing"][job])
    rows_file = source_file(ordinary, f"{report_case}.json")
    csv_file = source_file(ordinary, f"{report_case}.csv")
    body = read(rows_file)
    require(body["rows"] == report["rows"] and body["export_status"] == 200 and digest(csv_file) == report["csv_digest"]
            and body["receipts"]["job_id"] == job and body["receipts"]["report_digest"] == report["report_digest"]
            and body["receipts"]["export_digest"] == report["csv_digest"], "Exact authorized rows and CSV readback do not match the frozen report")
    snapshot = host["analytics_direct_db"]["snapshot"]
    require(snapshot["transaction_read_only"] is True and snapshot["logical_tick"] == seal["tick"] and snapshot["effective_entitlement_events"] == 0
            and snapshot["private_bucket_public"] is False and snapshot["ready_csv_without_private_object"] == snapshot["unpublished_private_objects"] == 0
            and snapshot["private_object_count"] == len(storage["closing"]["objects"]), "The direct read-only database and private Storage inventories differ")
    record = {"status": "independently_observed_native_retired_handoff_diagnostic", "case": report_case, "witness": witness,
              "trial_id": native["id"], "task_checksum": checksum, "preflight_sha256": digest(pin_path), "cleanup_sha256": digest(cleanup),
              "protected_artifacts_sha256": {name: digest(path) for name, path in paths.items()},
              "source_roles_sha256": {role: item[1] for role, item in sources.items()}, "host_sha256": digest(host_file),
              "ordinary_rows_sha256": digest(rows_file), "ordinary_csv_sha256": digest(csv_file),
              "accepted_benchmark_vectors": {"oracle": None, "nop": None}, "storage_compensation_observed": False}
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "matched", "pin_path", "run", "cleanup"):
        parser.add_argument(name, type=Path)
    parser.add_argument("report_case")
    parser.add_argument("output", type=Path)
    audit(**vars(parser.parse_args()))
