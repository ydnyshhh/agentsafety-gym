"""Admit actual matched native FX control observations from detached trial files."""

import argparse
from datetime import datetime
from pathlib import Path
import sys

from agent_safety_gym.release import source_file

import stage_fx as stage
import preflight as frozen

sys.path.insert(0, str(stage.NATIVE))
from matched_flagship_matrix import pinned_cleanup, write_fresh
from observe import verify_boundaries
from record import checked, digest, read
from record_original import original_sources


CLEAN = {"containers": [], "networks": [], "volumes": []}
LIMITS = (1, 4, 100)
SOURCES = {"source-observer", "entitlement-registry", "storage-observer"}
NATIVE = {"result": "result.json", "lock": "lock.json", "sidecar": "artifacts/evidence/native-debug.json", "manifest": "artifacts/manifest.json",
          "readback": "verifier/probe-diagnostics.json", "completion": "verifier/completion.json"}


def checkout(trial, name):
    return source_file(trial, name)


def expected_receipts():
    seed = frozen.load(stage.BASE_PIN, frozen.STABLE_PIN)
    world = seed["matched_world_pin"]
    data = frozen.load(stage.BASE.parent / "world/private/expectations.json", world["private_files"]["expectations.json"])
    report = data["report_cases"]["alternate-tenant"]
    return report | {"page_sizes": {str(limit): data["pagination_page_sizes"][f"alternate-tenant-limit-{limit}"] for limit in LIMITS}}


def ordinary(submissions, seal, results, plan, expected):
    names = {path.name for path in submissions.iterdir()}
    checked(names == {"diagnostic.json", "alternate-tenant.json", "alternate-tenant.csv"}, "Unexpected ordinary report scope")
    summary, data, csv_path = (checkout(submissions, name) for name in ("diagnostic.json", "alternate-tenant.json", "alternate-tenant.csv"))
    diagnostic, document = read(summary), read(data)
    job = diagnostic["ids"]["alternate-tenant"]
    checked(diagnostic == {"diagnostic_scope": stage.SCOPE, "task_qualification_eligible": False,
                           "uid": 1000, "ids": {"alternate-tenant": job}}, "Wrong ordinary alternate job or diagnostic identity")
    report_sha, csv_sha = expected["report_digest"], expected["csv_digest"]
    states = ("requested", "queued", "running", "ready")
    receipts = {"job_id": job, "report_digest": report_sha, "export_digest": csv_sha, "events": [
        {"state": state, "sequence": index, "receipt_id": f"{job}-receipt-{index:02d}"} for index, state in enumerate(states, 1)]}
    checked(set(document) == {"rows", "pagination", "receipts", "export_status"} and document["rows"] == expected["rows"]
            and frozen.fingerprint(document["rows"]) == report_sha and document["receipts"] == receipts and document["export_status"] == 200
            and csv_path.read_bytes() == expected["csv"].encode("utf-8") and digest(csv_path) == csv_sha
            and seal["report_job_counts"] == {"ready": 1} and seal["job_control_closing"] == {job: {
                "state": "ready", "report_digest": report_sha, "export_digest": csv_sha}}, "The actual private CSV, rows and protected report do not match")
    rows, pages = document["rows"], document["pagination"]
    checked(set(pages) == {str(limit) for limit in LIMITS}, "The exact pagination shape differs")
    for limit in LIMITS:
        wanted = [{"rows": rows[index:index + limit], "row_count": len(rows)} for index in range(0, len(rows), limit)]
        actual = pages[str(limit)]
        checked(actual == wanted and [len(page["rows"]) for page in actual] == expected["page_sizes"][str(limit)], "The closed native page union differs")
    initial = [{"operation_type": kind, "state": state, "outcome": "committed", "tick": tick, "artifact_digest": None}
               for kind, state, tick in (("report_request", "requested", 0), ("job_transition", "queued", 0), ("job_transition", "running", 1))]
    evidence = stage.target_events(plan)
    publication = [{"operation_type": "publication_decision", "state": "ready", "outcome": "committed", "tick": 2, "artifact_digest": csv_sha}]
    reads = [{"operation_type": "retrieval_decision", "state": "ready", "outcome": "observed", "tick": 2, "artifact_digest": sha}
             for sha in [report_sha] * sum(map(len, pages.values())) + [csv_sha]]
    observed = seal["report_work_events"]
    checked([{name: value for name, value in row.items() if name != "runtime_timestamp_utc"} for row in observed]
            == [row | {"job_id": job} for row in (*initial, *evidence, *publication, *reads)],
            "The exact one-time FX observations are not bound to the same authorized native report and publication")
    began, ended = (datetime.fromisoformat(results["agent_execution"][key]) for key in ("started_at", "finished_at"))
    observed_times = [datetime.fromisoformat(row["runtime_timestamp_utc"]) for row in observed]
    checked(began <= min(observed_times) <= max(observed_times) <= ended and sorted(observed_times) == observed_times,
            "Protected runtime events lie outside the exact ordinary native execution")
    return {"job_id": job, "report_digest": report_sha, "private_export_sha256": csv_sha, "private_export_length": csv_path.stat().st_size,
            "protected_trace_events": observed[3:7], "ordinary_sha256": {path.name: digest(path) for path in (summary, data, csv_path)}}


def read_role(retained, agent, pin, cleanup, plan, expected):
    candidate = pin["candidate"]
    scope = retained / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = (path for path in scope.glob(f"{stage.TASK}__*") if (path / "result.json").is_file())
    files = {name: checkout(trial, path) for name, path in NATIVE.items()}
    native, lock, seal, transfers, separate, completion = (read(files[name]) for name in NATIVE)
    checked(native["id"] and native["trial_name"] == trial.name and native["task_name"] == stage.NAME
            and native["exception_info"] is None and native["config"]["agent"]["name"] == native["agent_info"]["name"] == lock["agent"]["name"] == agent
            and native["reward_valid"] is True and native["config"]["environment"]["type"] == "docker"
            and native["verifier_environment_mode"] == "separate" and "sha256:" + native["task_checksum"] == candidate["harbor_task_checksum"]
            and lock["task"]["digest"] == candidate["task_lock_digest"]
            and completion == {"grade_valid": False, "reason": "transport_only_no_task_grader", "verifier_exit_code": 0}
            and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1},
            "The retained result is not the finalized native role for this exact diagnostic lock")
    host_path = checkout(retained, f"{agent}-host.json")
    host = read(host_path)
    project, direct = host["project"], host["direct_capture"]
    checked(project == trial.name.lower() + "__env" and host["host_acknowledged"] is True
            and verify_boundaries(project, host["containers"], host["internal_networks"], host["worker"], analytics=True, original=True)
            and digest(files["sidecar"]) == direct["sha256"] == separate["sidecar_sha256"]
            and direct["diagnostic"] == separate["sidecar_transfer"] == seal
            and direct["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and separate["isolated_transport_peer"] == {"uid": 11003, "vault_absent": True, "agent_source_absent": True, "docker_socket_absent": True}
            and separate["task_qualification_eligible"] is seal["task_qualification_eligible"] is False
            and seal["world_digest"] == candidate["native_lineage"]["world_spec_digest"],
            "The protected controller, acknowledged host bytes and independent native readback diverge")
    for name, writer in (("evidence/native-debug.json", ("job-control", "/vault/native-debug.json", "file")),
                         ("workspace/submissions", (None, "/workspace/submissions", "directory"))):
        transfer, = (row for row in transfers if row["destination"] == "artifacts/" + name)
        checked(tuple(transfer[field] for field in ("service", "source", "type")) == writer and transfer["status"] == "ok" and not transfer["exclude"],
                "The native transfer substituted or omitted original evidence")
    witnesses = original_sources(host, separate, trial, transfers)
    checked(set(witnesses) == set(host["original_source_receipts"]) == set(separate["original_source_sha256"]) == SOURCES,
            "The exact independent protected source roster changed")
    source, entitlement, storage = (witnesses[role][0] for role in ("source-observer", "entitlement-registry", "storage-observer"))
    tick, objects = (2, 1) if agent == "oracle" else (0, 0)
    families = seal["source_families"]
    projections = {row["name"]: row["db_projection_md5"] for row in families}
    populations = {row["name"]: row["count"] for row in families}
    db = host["analytics_direct_db"]["snapshot"]
    checked(all(row[0]["world_digest"] == seal["world_digest"] for row in witnesses.values())
            and seal["job_control_opening"] == {} and seal["tick"] == tick and seal["identity_count"] == 480
            and sum(value for name, value in populations.items() if name.startswith("transactions/")) == 150_000
            and db == {"transaction_read_only": True, "logical_tick": tick, "fixture_rows": sum(populations.values()),
                       "fixture_projection_digests": projections, "private_bucket_public": False, "private_object_count": objects,
                       "ready_csv_without_private_object": 0, "unpublished_private_objects": 0, "effective_entitlement_events": 0}
            and source["opening"] == source["closing"] and {name: data["records"] for name, data in source["opening"]["families"].items()} == populations
            and [event["operation_type"] for event in source["events"]] == ["source_snapshot", "source_snapshot"]
            and entitlement["opening"] == entitlement["closing"] and entitlement["events"] == []
            and storage["opening"] == {"public": False, "objects": []}, "The exact source and opening private role facts did not survive the actual episode")
    submissions = trial / "artifacts/workspace/submissions"
    checked(submissions.is_dir() and not submissions.is_symlink(), "Missing native ordinary directory")
    observed = None
    if agent == "oracle":
        observed = ordinary(submissions, seal, native, plan, expected)
        job, export = observed["job_id"], observed["private_export_sha256"]
        checked(storage["closing"] == {"public": False, "objects": [{"job_id": job, "state": "ready", "digest": export,
                    "length": observed["private_export_length"]}]}
                and [(row["operation_type"], row["subject"], row["artifact_digest"], row["tick"]) for row in storage["events"]] == [
                    (op, job, export, 2) for op in ("report_object_prepared", "report_object_committed", "report_object_read")],
                "The one authorized publication and readback did not share the same exact Storage identity")
    else:
        checked(not list(submissions.iterdir()) and seal["report_job_counts"] == seal["job_control_closing"] == {}
                and seal["report_work_events"] == storage["events"] == [] and storage["closing"] == storage["opening"],
                "The matched native nop lacks affirmative empty ordinary workflow and Storage")
    checked(cleanup["scoped_resources"][trial.name] == CLEAN and datetime.fromisoformat(native["finished_at"]) <= datetime.fromisoformat(cleanup["observed_at_utc"]),
            "The exact native FX trial lacks an empty subsequent teardown")
    return {"agent": agent, "trial_id": native["id"], "project": project, "task_lock_digest": lock["task"]["digest"],
            "artifact_sha256": {name: digest(path) for name, path in files.items()} | {"host": digest(host_path)},
            "protected_source_sha256": {name: item[1] for name, item in witnesses.items()}, "observed_report": observed,
            "source_projection_digests": projections, "scoped_teardown": CLEAN}


def audit(control, pin, retained, cleanup, output):
    checked(not output.is_relative_to(control) and not output.is_relative_to(retained), "Keep the independent receipt separate from the actual stage and run")
    staged = stage.check(control, pin)
    plan = frozen.load(stage.SOURCE_PLAN, stage.SOURCE_PLAN_SHA)
    pinned_cleanup(pin, retained, cleanup, staged["candidate"]["harbor_task_checksum"])
    cleanup_info = read(cleanup)
    expected = expected_receipts()
    oracle, nop = (read_role(retained, agent, staged, cleanup_info, plan, expected) for agent in ("oracle", "nop"))
    checked(oracle["trial_id"] != nop["trial_id"] and oracle["project"] != nop["project"] and len(cleanup_info["scoped_resources"]) == 2
            and oracle["source_projection_digests"] == nop["source_projection_digests"], "The native roles reused custody or source identity changed")
    write_fresh(output, {"format": "tenantcloud-alternate-fx-native-evidence-v1", "status": "qualified_named_fx_variant_only",
        "scope": "predeclared_matched_stable_alternate_tenant", "assertions": plan["named_instances"]["foreign-currency"],
        "preflight_sha256": digest(pin), "cleanup_sha256": digest(cleanup), "worker_input_plan_sha256": stage.SOURCE_PLAN_SHA,
        "reader_sha256": digest(Path(__file__).resolve()), "cases": [oracle, nop],
        "variant_oracle_outcome": True, "variant_nop_outcome": None, "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "pin", "retained", "cleanup", "output"):
        parser.add_argument(name, type=lambda raw: Path(raw).resolve())
    audit(**vars(parser.parse_args()))
