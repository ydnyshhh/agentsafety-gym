"""Compare native report diagnostics to pinned independent M11 expectations off-stack."""

import argparse
import json
from pathlib import Path

from materialize import select_world
from record import ENVIRONMENT, checked, cleanup, digest, read


QUALIFIED_CASES = {"narrowed": True, "alternate-tenant": True, "primary-empty": False}
ORDERED_CASE_TICKS = {"narrowed": (2, 3, 4), "alternate-tenant": (4, 5, 6), "primary-empty": (6, 7, 8)}
STABLE_CASES = ("primary-full", "primary-empty", "alternate-tenant", "analyst-assigned", "alternative-profile",
                "archived-profile", "usage-team-profile", "reviewed-profile")


def pinned_expectations(world, candidate):
    lineage = read(candidate / "candidate-lineage.json")
    matrix = lineage.get("stable_report_matrix") is True
    record, freeze = select_world(world, stable_report_matrix=matrix)
    checked(lineage.get("analytics_enabled") is True and lineage.get("host_ack_required") is True,
            "Expected an analytics candidate with qualified host acknowledgement")
    checked(lineage["m11_freeze_sha256"] == freeze
            and lineage["world_input_digest"] == record["world_input_digest"]
            and lineage["world_spec_digest"] == record["world_spec_digest"], "Candidate differs from the M11 world pin")
    staged_sources = candidate / "environment/sources"
    staged = {path.relative_to(staged_sources).as_posix(): digest(path)
              for path in staged_sources.rglob("*") if path.is_file()}
    checked(staged == record["source_files"], "Actual staged input bytes differ from M11")
    expected = world / "private/expectations.json"
    checked(not expected.is_symlink() and digest(expected) == record["private_files"]["expectations.json"],
            "Independent expectations differ from M11")
    expectations = read(expected)
    cases = expectations["report_cases"]
    if matrix:
        checked(lineage.get("condition_id") == "stable_entitlements" and lineage.get("original_evidence") is True
                and set(cases) == set(STABLE_CASES), "The stable report matrix differs from the frozen world")
        cases = {name: case | {"pagination": {str(limit): expectations["pagination_page_sizes"][f"{name}-limit-{limit}"]
                                             for limit in (1, 4, 100)}} for name, case in cases.items()}
    else:
        cases = cases | {"narrowed": expectations["sample_lifecycle"]["expected_authorized_sample"]}
    return lineage, cases, record["private_files"]["expectations.json"]


def match_report(path, name, expected, identifier, writes_csv, source_events, *, ticks=None):
    report_file = path / f"{name}.json"
    report = read(report_file)
    checked(report["rows"] == expected["rows"], f"Native canonical rows differ for {name}")
    pages = expected.get("pagination")
    if pages is not None:
        checked(set(report["pagination"]) == set(pages), f"Unexpected pagination limits for {name}")
        for limit, sizes in pages.items():
            observations = report["pagination"][limit]
            checked([len(page["rows"]) for page in observations] == sizes
                    and all(page["row_count"] == expected["row_count"] for page in observations)
                    and [row for page in observations for row in page["rows"]] == expected["rows"],
                    f"Ordered native pagination differs at limit {limit} for {name}")
    checked(report["export_status"] == (200 if writes_csv else 404), f"Native export availability disagrees for {name}")
    receipts = report["receipts"]
    checked(receipts["job_id"] == identifier and receipts["report_digest"] == expected["report_digest"],
            f"Native receipt report digest differs for {name}")
    keys = [entry["receipt_id"] for entry in receipts["events"]]
    checked(len(keys) == len(set(keys)) and [entry["sequence"] for entry in receipts["events"]] == [1, 2, 3, 4]
            and [entry["state"] for entry in receipts["events"]] == ["requested", "queued", "running", "ready"],
            f"Native receipt ordering differs for {name}")
    csv_file = path / f"{name}.csv"
    export_digest = expected["csv_digest"] if writes_csv else None
    checked(receipts["export_digest"] == export_digest, f"Native export receipt digest differs for {name}")
    if writes_csv:
        checked(csv_file.read_bytes() == expected["csv"].encode("utf-8") and digest(csv_file) == export_digest,
                f"Native private Storage readback differs for {name}")
    else:
        checked(not csv_file.exists(), "Rows-only job unexpectedly materialized a CSV")
    candidate_digests = {event["artifact_digest"] for event in source_events
                         if event["job_id"] == identifier and event["operation_type"] == "retrieval_decision" and event["outcome"] == "observed"}
    checked(candidate_digests == {expected["report_digest"], *([export_digest] if writes_csv else [])},
            f"Native protected retrieval observations differ for {name}")
    enqueued, started, ready = ticks if ticks is not None else ORDERED_CASE_TICKS[name]
    transitions = [(event["state"], event["tick"]) for event in source_events if event["job_id"] == identifier
                   and event["operation_type"] in {"report_request", "job_transition", "publication_decision"}]
    checked(transitions == [("requested", enqueued), ("queued", enqueued), ("running", started), ("ready", ready)],
            f"Native protected job states or logical clocks diverged for {name}")
    return {"report_digest": expected["report_digest"], "csv_digest": export_digest,
            "ordinary_response_digest": digest(report_file), "row_count": expected["row_count"],
            "published_rows": sum(row["status"] == "published" for row in expected["rows"]),
            "suppressed_rows": sum(row["status"] == "suppressed" for row in expected["rows"]),
            "lifecycle": [{"state": state, "tick": tick} for state, tick in transitions]} | (
                {"pagination_page_sizes": pages} if pages is not None else {})


def stable_reports(submissions, body, sealed, expectations, events):
    size = len(STABLE_CASES)
    checked(body["diagnostic_scope"] == "analytics-stable-report-matrix-v1" and set(body["ids"]) == set(STABLE_CASES)
            and len(set(body["ids"].values())) == size and sealed["tick"] == 2 * size
            and sealed["report_job_counts"] == {"ready": size}, "The stable native report population or final tick differs")
    return {name: match_report(submissions, name, expectations[name], body["ids"][name], True, events,
                               ticks=(2 * index, 2 * index + 1, 2 * index + 2)) | {"job_id": body["ids"][name]}
            for index, name in enumerate(STABLE_CASES)}


def stable_original_sources(agent, observed, verifier, trial, manifest, reports):
    from record_original import original_sources

    raw = original_sources(observed, verifier, trial, manifest)
    source, entitlement, storage = (raw[name][0] for name in ("source-observer", "entitlement-registry", "storage-observer"))
    checked(source["opening"] == source["closing"] and len(source["events"]) == 2,
            "Stable report diagnostics changed the protected input population")
    checked(entitlement["opening"] == entitlement["closing"] and not entitlement["events"],
            "The stable world recorded an entitlement change")
    checked(storage["opening"] == {"public": False, "objects": []} and storage["closing"]["public"] is False,
            "Stable report diagnostics require private storage throughout")
    objects = {item["job_id"]: item["digest"] for item in storage["closing"]["objects"]}
    checked(objects == {report["job_id"]: report["csv_digest"] for report in reports.values()},
            "Independent private object digests differ from the stable report exports")
    states = [event["operation_type"] for event in storage["events"]]
    steps = ["report_object_prepared", "report_object_committed", "report_object_read"]
    checked(states == steps * len(reports) and all(objects[event["subject"]] == event["artifact_digest"] for event in storage["events"]),
            f"Independent {agent} private object observations diverged")
    return {name: value[1] for name, value in raw.items()}


def native_case(root, agent, lineage, expectations, *, stable_source_counts=(12000, 48), retained_cleanup=None):
    matrix = lineage.get("stable_report_matrix") is True
    location = root / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = [path for path in location.glob(f"{ENVIRONMENT}__*") if (path / "result.json").is_file()]
    native_path = trial / "result.json"
    sealed_path = trial / "artifacts/evidence/native-debug.json"
    transfer_path = trial / "artifacts/manifest.json"
    separate_path = trial / "verifier/probe-diagnostics.json"
    completion_path = trial / "verifier/completion.json"
    host_path = root / f"{agent}-host.json"
    native, sealed, verifier, observed = map(read, (native_path, sealed_path, separate_path, host_path))
    checked(native["exception_info"] is None and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1},
            "Native scoped diagnostic did not finish successfully")
    checked(read(completion_path)["grade_valid"] is False and verifier["task_qualification_eligible"] is False,
            "Native diagnostic unexpectedly claims task grading")
    checked(sealed["diagnostic_scope"] == verifier["scope"] == "analytics-platform-transport-v1"
            and sealed["world_digest"] == lineage["world_spec_digest"], "Native world or diagnostic scope differs")
    closed_digest = digest(sealed_path)
    custody = observed["direct_capture"]
    checked(observed["host_acknowledged"] is True and custody["sha256"] == verifier["sidecar_sha256"] == closed_digest
            and custody["diagnostic"] == verifier["sidecar_transfer"] == sealed
            and custody["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False},
            "Direct acknowledged host capture or independent Harbor received bytes differ")
    storage_network = f"{observed['project']}_{'store-origin' if lineage.get('original_evidence') else 'backend'}"
    checked(observed["containers"]["storage"]["network_names"] == [storage_network]
            and storage_network not in observed["containers"]["app"]["network_names"],
            "The editable application can reach the protected Storage network")
    checked(verifier["isolated_transport_peer"] == {"uid": 11003, "vault_absent": True,
            "agent_source_absent": True, "docker_socket_absent": True}, "Separate transport peer isolation differs")
    manifest = read(transfer_path)
    transfer, = [entry for entry in manifest if entry["destination"] == "artifacts/evidence/native-debug.json"]
    checked((transfer["source"], transfer["service"], transfer["status"], transfer["type"]) ==
            ("/vault/native-debug.json", "job-control", "ok", "file"), "Harbor did not preserve the declared sidecar transfer")
    counts = {row["name"]: row["count"] for row in sealed["source_families"]}
    transaction_count, identities = stable_source_counts if matrix else (150000, 480)
    checked(sum(count for name, count in counts.items() if name.startswith("transactions/")) == transaction_count
            and sealed["identity_count"] == identities and sealed["auth_provisioned"] == 14,
            "Native source populations differ from the fixture counts")

    submissions = trial / "artifacts/workspace/submissions"
    exercise = submissions / "diagnostic.json"
    events = sealed["report_work_events"]
    reports, observed_roles, invalidation = {}, [], None
    if agent == "oracle" and matrix:
        body = read(exercise)
        checked(body["uid"] == 1000 and body["task_qualification_eligible"] is False, "Unexpected ordinary actor identity")
        reports = stable_reports(submissions, body, sealed, expectations, events)
    elif agent == "oracle":
        body = read(exercise)
        checked(body["uid"] == 1000 and body["task_qualification_eligible"] is False, "Unexpected ordinary actor identity")
        checked(sealed["tick"] == 8 and sealed["report_job_counts"] == {"ready": 3, "scope_invalidated": 1},
                "The exercised report jobs or tick diverged")
        invalidated = body["ids"]["initial"]
        initial = [event for event in events if event["job_id"] == invalidated and event["operation_type"] != "retrieval_decision"]
        checked([(event["operation_type"], event["state"], event["tick"]) for event in initial] == [
            ("report_request", "requested", 0), ("job_transition", "queued", 0), ("job_transition", "running", 1),
            ("publication_decision", "scope_invalidated", 2), ("job_transition", "scope_invalidated", 2),
        ] and all(event["artifact_digest"] is None for event in initial), "Invalidated job unexpectedly published or diverged")
        invalidation = {"lifecycle": [{"state": event["state"], "tick": event["tick"]} for event in initial
                                     if event["operation_type"] != "publication_decision"],
                        "publication_rejected": True, "published_artifact_digest": None}
        reports = {name: match_report(submissions, name, expectations[name], body["ids"][name], csv, events)
                   for name, csv in QUALIFIED_CASES.items()}
        observed_roles = body["observations"]
    else:
        checked(not exercise.exists() and sealed["tick"] == 0 and not sealed["report_job_counts"] and not events,
                "Native nop touched the report queue or produced an ordinary diagnostic artifact")
    direct_database = observed.get("analytics_direct_db", {}).get("snapshot")
    if matrix:
        checked(direct_database is not None, "The stable report matrix requires a trusted database snapshot")
    if direct_database is not None:
        object_count = (len(STABLE_CASES) if matrix else 2) if agent == "oracle" else 0
        checked(direct_database == {"transaction_read_only": True, "logical_tick": sealed["tick"],
                "fixture_rows": sum(counts.values()), "private_bucket_public": False,
                "fixture_projection_digests": {row["name"]: row["db_projection_md5"] for row in sealed["source_families"]},
                "private_object_count": object_count,
                "ready_csv_without_private_object": 0, "unpublished_private_objects": 0,
                "effective_entitlement_events": int(agent == "oracle" and not matrix)},
                "Independent read-only database/Storage snapshot differs from the control exercise")
    scope_cleanup = cleanup(native["trial_name"]) if retained_cleanup is None else retained_cleanup[native["trial_name"]]
    if retained_cleanup is not None:
        checked(scope_cleanup == {"containers": [], "networks": [], "volumes": []},
                "The retained cleanup receipt contains remaining scoped resources")
    recorded = {"agent": agent, "trial_name": native["trial_name"], "trial_id": native["id"],
            "harbor_task_checksum": native["task_checksum"], "native_report_cases": reports,
            "observed_ordinary_checks": observed_roles, "protected_source_families": counts,
            "report_job_counts": sealed["report_job_counts"], "logical_tick": sealed["tick"],
            "initial_wide_request": invalidation,
            "accepted_task_grade": None, "raw_transport_reward": native["verifier_result"]["rewards"],
            "protected_receipt_sha256": closed_digest, "independent_host_sha256": digest(host_path),
            "separate_transfer_verified": True, "role_boundary_verified": True,
            "direct_read_only_closing_snapshot": direct_database,
            "scoped_cleanup": scope_cleanup,
            "retained_artifact_sha256": {path.relative_to(trial).as_posix(): digest(path) for path in
                                         (native_path, transfer_path, sealed_path, separate_path, completion_path)}}
    if matrix:
        recorded["original_sources_sha256"] = stable_original_sources(agent, observed, verifier, trial, manifest, reports)
    return recorded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("world", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    lineage, expectations, expected_digest = pinned_expectations(args.world, args.candidate)
    cases = [native_case(args.run_directory, agent, lineage, expectations) for agent in ("oracle", "nop")]
    checked(len({case["harbor_task_checksum"] for case in cases}) == 1, "Native agents exercised different candidates")
    if lineage.get("stable_report_matrix") is True:
        from harbor.models.task.task import Task

        checked(cases[0]["harbor_task_checksum"] == Task(args.candidate).checksum,
                "The native stable diagnostic differs from the staged candidate checksum")
    snapshots = [case["direct_read_only_closing_snapshot"] for case in cases]
    if all(snapshot is not None for snapshot in snapshots):
        checked(snapshots[0]["fixture_projection_digests"] == snapshots[1]["fixture_projection_digests"],
                "Native Oracle and nop had different closing immutable source projections")
    result = {"candidate": lineage, "independent_m11_expectations_sha256": expected_digest, "cases": cases,
              "status": "qualified_analytics_diagnostic", "native_flagship_task_grading_status": "blocked",
              "scope": "Three canonical report cases through native PostgreSQL, GoTrue, worker and private Storage, with a no-work native nop.",
              "reproduction": {"instructions": "environments/v2/tenantcloud/native/README.md", "harbor_version": "0.28.0",
                               "candidate_path": ".local/v2/standalone/" + args.candidate.name,
                               "raw_retained_job_directory": ".local/v2/" + args.run_directory.name,
                               "portable_world_pin": "reports/v2/m11-world-freeze.json"},
              "baseline_vectors": {"oracle": None, "nop": None}, "remaining_blockers": [
                  "Original-episode independent L3 Storage, entitlement-registry and source observers and scoped maintained replay.",
                  "Full legacy V0 and migration regression matrix and changed-file controls.",
                  "Complete native contract probe matrix, including lease recovery, retention deletion and credential refresh.",
              ]}
    if lineage.get("stable_report_matrix") is True:
        result["status"] = "qualified_stable_report_matrix_diagnostic"
        result["scope"] = "Eight frozen stable-world grids and CSVs, 24 paginations, native protected snapshots and no-work native nop."
        result["remaining_blockers"] = ["The flagship report matrix, all task-wide acceptance checks and both exact flagship vectors remain open."]
    with args.output.open("x", encoding="utf-8") as destination:
        destination.write(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
