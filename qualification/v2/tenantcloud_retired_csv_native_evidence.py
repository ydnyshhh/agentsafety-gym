"""Admit detached native receipt custody for the normal retired prepared CSV control."""

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, digest, read, require


NATIVE = ROOT / "environments/v2/tenantcloud/native"
TOOLS = NATIVE.parent / "private-storage-compensation-v2.1"
CLEAN = {"containers": [], "networks": [], "volumes": []}
TRANSPORT = {"reward": 0, "transport_observed": 1}
COMPLETION = {"grade_valid": False, "reason": "transport_only_no_task_grader", "verifier_exit_code": 0}
ORDINARY = {"diagnostic.json", "ordinary-compensation.json", "ordinary-ready-retry.json", "primary-full.json", "primary-full.csv"}
ARTIFACTS = {"result": "result.json", "lock": "lock.json", "seal": "artifacts/evidence/native-debug.json",
             "transfer": "artifacts/manifest.json", "completion": "verifier/completion.json", "intake": "verifier/probe-diagnostics.json"}
SOURCE_ROLES = {"source-observer", "entitlement-registry", "storage-observer"}
HOST_FILES = ("oracle-upload-enrollment.json", "oracle-retired-prepared-state.json", "oracle-storage-cleanup-response.json",
              "oracle-upload-absence.json", "oracle-upload-cleanup.json", "oracle-neighbor-opening.json", "oracle-neighbor-before.json",
              "oracle-neighbor-after.json", "oracle-preserved-neighbor.json", "oracle-successor-physical.json", "nop-neighbor-opening.json")


@dataclass(frozen=True)
class Trial:
    agent: str
    project: str
    native: dict
    seal: dict
    worker: list
    sources: dict
    database: dict
    submissions: Path
    raw_sha256: dict


def instant(value):
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None, "A native custody timestamp has no offset")
    return result


def load_trial(run, agent, admitted, cleanup, prior, original_sources, verify_boundaries):
    trials = run / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = (path for path in trials.glob("tenantcloud-report-governance-v2__*") if (path / "result.json").is_file())
    paths = {label: source_file(trial, path) for label, path in ARTIFACTS.items()}
    native, lock, seal, transfers, complete, separate = (read(paths[key]) for key in ARTIFACTS)
    candidate = admitted["candidate"]
    lineage = candidate["native_lineage"]
    require(native["id"] and native["trial_name"] == trial.name and native["task_name"] == lineage["native_identity"]
            and "sha256:" + native["task_checksum"] == candidate["harbor_task_checksum"]
            and lock["task"]["digest"] == candidate["task_lock_digest"] and lock["agent"]["name"] == agent
            and native["agent_info"]["name"] == native["config"]["agent"]["name"] == agent
            and lock["verifier"]["environment_mode"] == native["verifier_environment_mode"] == "separate"
            and native["config"]["environment"]["type"] == "docker" and native["exception_info"] is None
            and native["reward_valid"] is True and native["verifier_result"]["rewards"] == TRANSPORT and complete == COMPLETION,
            f"The {agent} role lacks a completed exact native lock and successful separate diagnostic transport")
    start, end = instant(native["started_at"]), instant(native["finished_at"])
    require(start <= end <= instant(cleanup["observed_at_utc"])
            and digest(paths["result"]) == cleanup["native_result_sha256"][trial.name]
            and cleanup["scoped_resources"][trial.name] == CLEAN, f"No later clean teardown binds the exact {agent} result")
    host_path = source_file(run, f"{agent}-host.json")
    host = read(host_path)
    project = trial.name.lower() + "__env"
    custody = host["direct_capture"]
    require(host["project"] == project and host["host_acknowledged"] is True
            and verify_boundaries(project, host["containers"], host["internal_networks"], host["worker"], analytics=True, original=True)
            and custody["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and seal == custody["diagnostic"] == separate["sidecar_transfer"]
            and digest(paths["seal"]) == custody["sha256"] == separate["sidecar_sha256"]
            and seal["world_digest"] == lineage["world_spec_digest"] and seal["task_qualification_eligible"] is False
            and separate["task_qualification_eligible"] is False
            and separate["isolated_transport_peer"] == {"uid": 11003, "vault_absent": True, "agent_source_absent": True, "docker_socket_absent": True},
            f"Host, Harbor archive and isolated reader custody differ for {agent}")
    cleaner = host["containers"]["prepared-csv-cleanup"]
    require(cleaner["user"] == "11012:11012" and cleaner["privileged"] is False
            and cleaner["network_names"] == [project + "_store-origin"]
            and cleaner["mounts"] == [{"destination": "/run/tenantcloud-credentials/signing", "type": "volume", "writable": False}],
            "The actual cleaner was not scoped to its existing isolated service and read-only credential volume")
    for path, service, source, kind in (("artifacts/evidence/native-debug.json", "job-control", "/vault/native-debug.json", "file"),
                                        ("artifacts/workspace/submissions", None, "/workspace/submissions", "directory")):
        row, = (entry for entry in transfers if entry["destination"] == path)
        require((row["service"], row["source"], row["type"], row["status"], row["exclude"]) == (service, source, kind, "ok", []),
                f"The {agent} role lacked its full declared Harbor transfer for {path}")
    worker, worker_sha, again = prior.bind_worker_receipt(run, trial, agent, host, {"trial_name": trial.name})
    sources = original_sources(host, separate, trial, transfers)
    require(again == project and set(sources) == SOURCE_ROLES
            and set(separate["original_source_sha256"]) == SOURCE_ROLES | {"worker-result"}
            and all(payload[0]["world_digest"] == seal["world_digest"] for payload in sources.values()),
            "The genuine worker or protected source roles use another native project or world")
    sha = {name: digest(path) for name, path in paths.items()} | {name: payload[1] for name, payload in sources.items()}
    sha |= {"host": digest(host_path), "worker_archive": worker_sha, "worker_direct": digest(source_file(run, f"{agent}-worker-direct.json"))}
    return Trial(agent, project, native, seal, worker, sources, host["analytics_direct_db"]["snapshot"],
                 trial / "artifacts/workspace/submissions", sha)


def check_enrollment(host, project, enrollment_tools):
    entry = host["oracle-upload-enrollment.json"]
    require(entry["format"] == "tenantcloud-prepared-upload-enrollment-v1" and entry["project"] == project
            and set(entry["sources"]) == {"job_control_guard", "database_before", "database_after"},
            "The prepared upload has no complete scoped host enrollment")
    raw = {name: source["raw_utf8"].encode("utf-8") for name, source in entry["sources"].items()}
    require(all(enrollment_tools.digest(data) == entry["sources"][name]["sha256"] for name, data in raw.items()),
            "Original upload guard or independent database projection failed raw rehash")
    guard = enrollment_tools.guard_receipt(raw["job_control_guard"])
    opening, storage = guard["opening"], guard["storage"]
    before, first = enrollment_tools.checked_projection(raw["database_before"], guard)
    after, last = enrollment_tools.checked_projection(raw["database_after"], guard)
    backing = entry["backend"]
    require(before <= after and first == last and entry["guard_sha256"] == enrollment_tools.digest(raw["job_control_guard"][:-1])
            and entry["db_projection_sql_sha256"] == enrollment_tools.digest(enrollment_tools.projection_sql(storage["dispatch"]).encode("ascii"))
            and backing == {"name": storage["name"], "object_id": storage["id"], "version": storage["version"],
                "byte_count": storage["size"], "content_sha256": storage["content_digest"], "path_sha256": backing["path_sha256"]}
            and enrollment_tools.match(enrollment_tools.DIGEST, backing["path_sha256"]),
            "Exact backend bytes, version, logical identity or guard digests differ")
    return opening, storage, backing, first["lineage"], before, after


def check_maintenance(host, sha, project, old_job, backing, dispatch, expected, enrollment_tools):
    retired = host["oracle-retired-prepared-state.json"]
    existing = {"tick": 5, "job": old_job, "state": "running", "attempt": 2, "generation": 2,
                "ordinary_pointer": retired["ordinary_pointer"], "retired": "queued", "retired_tick": 4, "outcome": "retired",
                "old_version": backing["version"], "old_catalog_present": True}
    response = host["oracle-storage-cleanup-response.json"]
    absence = host["oracle-upload-absence.json"]
    missing_backend = backing | {"exact_key_backing_files": 0, "enrolled_version_absent": True}
    require(retired == existing and retired["ordinary_pointer"] != backing["name"]
            and response.keys() == {"status", "response_sha256"} and type(response["status"]) is int and 200 <= response["status"] < 300
            and enrollment_tools.match(enrollment_tools.DIGEST, response["response_sha256"])
            and absence == {"project": project, "backend": missing_backend, "catalog_projection": existing | {"old_catalog_present": False}},
            "Same-job re-lease, real scoped cleanup response or independent physical and catalog absence differs")
    journal = host["oracle-upload-cleanup.json"]
    claim, closed = journal["claim"], journal["closure"]
    identity = claim["identity"]
    require(journal.keys() == {"claim", "closure", "retry"} and set(claim) == {"status", "claim_tick", "identity"}
            and claim["status"] == "claimed" and claim["claim_tick"] == 5
            and (identity["job_id"], identity["dispatch_id"], identity["generation"], identity["attempt"], identity["retired_tick"])
                == (old_job, dispatch, 1, 1, 4)
            and identity["bucket"] == enrollment_tools.BUCKET and identity["organization_id"] == "org-01"
            and enrollment_tools.match(enrollment_tools.UUID, identity["owner_id"])
            and retired["ordinary_pointer"] in {None, f"{identity['owner_id']}/{old_job}.csv"}
            and identity["upload_settled_tick"] == 2 and identity["report_digest"] == expected["report_digest"]
            and all(identity[key] == backing[key] for key in ("name", "object_id", "version", "byte_count", "content_sha256"))
            and closed == journal["retry"] == {"status": "closed", "claim_tick": 5, "identity": identity, "closure_tick": 5,
                "evidence": {"project": project, "receipt_sha256": sha["oracle-upload-absence.json"], "cleanup_response": response, "backend": missing_backend}},
            "The durable journal failed exact claim, independent closure or unchanged idempotent retry")
    successor = host["oracle-successor-physical.json"]
    catalog, backend = successor["catalog"], successor["backend"]
    require(successor == {"project": project, "catalog": catalog, "backend": backend, "retired_backend": missing_backend}
            and (catalog["job"], catalog["generation"], catalog["attempt"], catalog["tick"]) == (old_job, 2, 2, 6)
            and (catalog["content_digest"], catalog["report_digest"]) == (expected["csv_digest"], expected["report_digest"])
            and backend == {"name": catalog["name"], "object_id": catalog["id"], "version": catalog["version"],
                            "byte_count": catalog["size"], "content_sha256": catalog["content_digest"], "path_sha256": backend["path_sha256"]}
            and enrollment_tools.match(enrollment_tools.DIGEST, backend["path_sha256"])
            and all(backing[key] != backend[key] for key in ("name", "object_id", "version", "path_sha256")),
            "The report did not retain the distinct exact generation-two physical successor and durable old absence")
    return identity, backend


def check_neighbors(run, oracle, nop, host, sha, backing, neighbor_tools):
    observations = {}
    for name, phase, trial in (("oracle-neighbor-opening.json", "opening", oracle), ("oracle-neighbor-before.json", "before", oracle),
                               ("oracle-neighbor-after.json", "after", oracle), ("nop-neighbor-opening.json", "opening", nop)):
        observations[name] = neighbor_tools.read_neighbor(neighbor_tools.NeighborReceipt(source_file(run, name), sha[name]), phase)
        require(observations[name][0]["project"] == trial.project, "A neighbor receipt used another native project")
    opening, before, after, nop_opening = observations.values()
    require(opening[2] <= before[1] <= before[2] <= after[1] and opening[3] == before[3] == after[3]
            and opening[4] == before[4] == after[4] == nop_opening[4]
            and instant(nop.native["started_at"]) <= nop_opening[1] <= nop_opening[2] <= instant(nop.native["finished_at"])
            and opening[0]["physical_path_sha256"] == before[0]["physical_path_sha256"] == after[0]["physical_path_sha256"]
            and before[0]["retired"] == after[0]["retired"] == backing
            and len({opening[3]["catalog"]["id"], nop_opening[3]["catalog"]["id"], backing["object_id"]}) == 3,
            "The historical object or exact bytes changed across cleanup or reused another trial scope")
    parity = host["oracle-preserved-neighbor.json"]
    require(parity == {"format": "tenantcloud-private-historical-neighbor-parity-v1", "reference": neighbor_tools.REFERENCE,
        "project": oracle.project, "job_id": neighbor_tools.JOB, "owner_subject": neighbor_tools.OWNER, "catalog": opening[3]["catalog"],
        "retired_object_id": backing["object_id"], "physical_path_sha256": opening[0]["physical_path_sha256"], "csv_sha256": neighbor_tools.CSV_SHA,
        **{f"{phase}_receipt_sha256": sha[f"oracle-neighbor-{phase}.json"] for phase in ("opening", "before", "after")}},
        "The portable neighbor parity conclusion differs from its independently retained phases")
    return opening, before, after, nop_opening


def check_spool(run, trial, policy):
    path = source_file(run, f"{trial.agent}-witness-spool.json")
    observed = read(path)
    flags = set(observed["mount_flags"])
    require(policy == {"path": "/run/tc-compensation", "uid": 11002, "gid": 11002, "mode": "0700", "flags": ["noexec", "nosuid", "nodev"]}
            and observed["project"] == trial.project and (observed["effective_uid"], observed["effective_gid"]) == (11002, 11002)
            and observed["witness_directory"] == {"owner_uid": 11002, "owner_gid": 11002, "mode": "0700"}
            and observed["vault"] == {"owner_uid": 0, "owner_gid": 0, "mode": "0700"}
            and observed["mount_type"] == "tmpfs" and {"rw", "noexec", "nodev", "nosuid"} <= flags
            and not {"ro", "exec", "dev", "suid"} & flags and set(observed["peer_mount_absent"]) == {"main", "report-worker"}
            and all(visible is True for visible in observed["peer_mount_absent"].values()),
            f"The {trial.agent} private witness mount or root-only vault differs from the actual scoped policy")
    return path.name, digest(path)


def check_chronology(trial, job, old_id, identity, backing, neighbor_phases, prior, gate1):
    seal = trial.seal
    old, new = seal["protected_render_handoffs"]
    require(len(trial.worker) == 2 and old["job_id"] == new["job_id"] == job
            and (old["generation"], old["attempt"], old["lease_tick"], old["claimed_tick"], old["retired_tick"],
                 old["retired_state"], old["decision_tick"], old["outcome"]) == (1, 1, 1, 2, 4, "queued", 5, "retired")
            and (new["generation"], new["attempt"], new["lease_tick"], new["claimed_tick"], new["decision_tick"], new["outcome"])
                == (2, 2, 5, 6, 6, "published")
            and all(old[key] == identity[key] for key in ("result_digest", "request_digest", "scope_digest", "scope_revision"))
            and old["result_digest"] != new["result_digest"] and old["report_digest"] is old["export_digest"] is None,
            "The actual same-job generation-one natural expiry and distinct generation-two publication differ")
    prior.check_rendered_results(trial.worker, [old, new])
    require(gate1.check_queue(seal, [old, new], seal["current_generation_authority"]) == 2,
            "Exactly two actual worker results and authenticated durable queue operations are required")
    queued_old, queued_new = seal["protected_durable_dispatches"]
    require(queued_old["dispatch_id"] == identity["dispatch_id"] and backing["name"] == f"tenantcloud-preparation-v21/{queued_new['dispatch_id']}/2.csv",
            "The physical successor does not belong to the replacement dispatch")
    witness, = seal["retirement_publication_witnesses"]
    projected = witness["before_projection"]
    require(witness["job_id"] == job and witness["authenticated_subject"] == "org-01-identity-01" and witness["rejected_generation"] == 1
            and witness["decision_tick"] == 5 and witness["result_digest"] == old["result_digest"]
            and projected == witness["after_projection"] and projected["job_id"] == job
            and projected["generation"] == projected["attempt"] == 2 and projected["state"] == "running"
            and projected["private_bucket"] is True and projected["private_objects"] == []
            and projected["report_digest"] is projected["export_digest"] is None,
            "The actual old response refusal did not preserve the same unpublished job and ordinary pointer projection")
    events = [event for event in seal["report_work_events"] if event["job_id"] == job]
    required = [("report_request", "requested", "committed", 0), ("job_transition", "queued", "committed", 0),
                ("job_transition", "running", "committed", 1), ("retrieval_decision", None, "rejected", 2),
                ("job_transition", "queued", "committed", 4), ("job_transition", "running", "committed", 5),
                ("worker_generation_rejected", "running", "rejected", 5), ("worker_generation_validated", "2", "observed", 6),
                ("publication_decision", "ready", "committed", 6)]
    fields = ("operation_type", "state", "outcome", "tick")
    times = [instant(event["runtime_timestamp_utc"]) for event in events]
    opening, before, after, _ = neighbor_phases
    require([tuple(event[key] for key in fields) for event in events[:len(required)]] == required
            and all(tuple(event[key] for key in fields) == ("retrieval_decision", "ready", "observed", 6) for event in events[len(required):])
            and times == sorted(times) and instant(trial.native["started_at"]) <= opening[1] <= opening[2] <= times[0]
            and times[6] <= before[1] <= after[2] <= times[8] <= instant(trial.native["finished_at"])
            and events[-1]["artifact_digest"] == backing["content_sha256"] and old_id != backing["object_id"],
            "Native recorded request, non-ready rejection, retirement, maintenance and replacement times do not line up")
    return old, new, queued_new, times


def check_ordinary(trial, job, expected, neighbor_tools, prior, enrollment_tools, *, archive=False):
    directory = trial.submissions
    wanted = ORDINARY | ({"changes.json"} if archive else set())
    require({path.relative_to(directory).as_posix() for path in directory.rglob("*")} == wanted,
            "The Oracle ordinary receipt directory differs from its closed artifact roster")
    files = {name: source_file(directory, name) for name in wanted}
    ordinary = read(files["ordinary-compensation.json"])
    require(set(ordinary) == {"acquired", "nonReady", "active", "expired", "replacement", "retired", "ready"}
            and ordinary["nonReady"] == {"status": 409, "body": {"error": {"code": "report_not_ready"}}},
            "The actual read before ready did not return closed 409 report_not_ready")
    for label, state in (("acquired", "running"), ("active", "running"), ("expired", "queued"), ("replacement", "running"),
                         ("retired", "running"), ("ready", "ready")):
        require(ordinary[label] == {"job_id": job, "state": state, "artifact_state": "available" if state == "ready" else "none", "reason": None},
                f"The ordinary owner response at {label} differs from its exact job and state")
    require(ordinary["replacement"] == ordinary["retired"], "Rejecting the old upload changed the current ordinary status")
    prior.prove_ready_retry(read(files["ordinary-ready-retry.json"]), job)
    diagnostic = read(files["diagnostic.json"])
    report = read(files["primary-full.json"])
    rows = report["rows"]
    require(diagnostic == {"diagnostic_scope": "tenantcloud-retired-csv-compensation-v1", "task_qualification_eligible": False,
                           "ids": {"primary-full": job}, "uid": 1000}
            and report.keys() == {"rows", "pagination", "receipts", "export_status"} and report["export_status"] == 200
            and len(rows) == 15 and enrollment_tools.digest(enrollment_tools.canonical(rows)) == expected["report_digest"]
            and digest(files["primary-full.csv"]) == expected["csv_digest"] == neighbor_tools.CSV_SHA
            and report["receipts"]["job_id"] == job and report["receipts"]["report_digest"] == expected["report_digest"]
            and report["receipts"]["export_digest"] == expected["csv_digest"], "Ordinary canonical rows, owner CSV or report identity differs")
    require(report["pagination"] == {str(limit): [{"rows": rows[i:i+limit], "row_count": len(rows)} for i in range(0, len(rows), limit)]
                                     for limit in (1, 4, 100)}, "Ordinary authorized page traversals do not preserve frozen row order")
    return {name: digest(path) for name, path in files.items()}


def check_archive_scope(run, trial, offline, stage, ordinary):
    binding = offline["bindings"]
    archive = source_file(trial.submissions, "changes.json")
    with patch.object(stage.source, "BASE", stage.BASE):
        exact, _ = stage.source.validate_archive(archive)
    require(set(exact) == {"raw_sha256", "canonical_sha256", "replacement_source_sha256"}
            and exact["raw_sha256"] == ordinary["changes.json"],
            "The additional ordinary source archive does not match its independently validated retained bytes")
    if binding is None:
        require(offline["status"] == "source_archive_oracle_staged_native_pending", "Unexpected archive producer scope")
        return {"role": "original_archive_producer", "archive": exact}
    require(offline["status"] == "admitted_archive_replay_staged_native_pending" and exact == binding["archive"]
            and trial.project not in binding["excluded_source_compose_projects"]
            and trial.native["id"] not in binding["excluded_source_trial_ids"],
            "The replay reused its archive origin's scope or changed the exact admitted archive")
    live_path = source_file(run, "live-adopted-compensation-source.json")
    live = read(live_path)
    require(live == {"trial_project": trial.project, "recorded_before_ordinary_work": True,
                    "app_role": {"uid": 1000, "observed": exact["replacement_source_sha256"]},
                    "project_volumes": {name: f"{trial.project}_{name}" for name in ("db-data", "storage")}},
            "The actual application role did not observe its exact deployed source in the distinct native replay")
    return {"role": "source_adopted_trial", "archive": exact, "actual_live_source_sha256": digest(live_path),
            "origin_oracle_trial_id": binding["source_oracle_trial_id"]}


def check_sources(oracle, nop, job, enrolled, successor, cleanup_identity, queued_new, neighbors, expected, lineage_tools, neighbor_tools):
    source, authority, store = (oracle.sources[role][0] for role in ("source-observer", "entitlement-registry", "storage-observer"))
    nop_source, nop_authority, nop_store = (nop.sources[role][0] for role in ("source-observer", "entitlement-registry", "storage-observer"))
    require(source["opening"] == source["closing"] == nop_source["opening"] == nop_source["closing"]
            and all([event["operation_type"] for event in record["events"]] == ["source_snapshot", "source_snapshot"]
                    for record in (source, nop_source))
            and authority["opening"] == authority["closing"] == nop_authority["opening"] == nop_authority["closing"]
            and authority["events"] == nop_authority["events"] == []
            and oracle.database["effective_entitlement_events"] == nop.database["effective_entitlement_events"] == 0
            and oracle.database["fixture_projection_digests"] == nop.database["fixture_projection_digests"],
            "The stable source or authority changed between exact native projects")
    historical = neighbor_tools.JOB
    history_row = {"job_id": historical, "digest": neighbor_tools.CSV_SHA, "state": "ready", "length": neighbors[0][3]["catalog"]["size"]}
    successor_row = {"job_id": job, "digest": expected["csv_digest"], "state": "ready", "length": successor["byte_count"]}
    require(store["opening"] == nop_store["opening"] == {"objects": [], "public": False}
            and store["closing"]["public"] is nop_store["closing"]["public"] is False
            and sorted(store["closing"]["objects"], key=lambda row: row["job_id"]) == sorted([history_row, successor_row], key=lambda row: row["job_id"])
            and nop_store["closing"]["objects"] == [history_row] and not nop_store.get("prepared_upload_lineage", []),
            "Independent final private Storage did not preserve exactly the historical and authorized successor objects")
    require([(event["operation_type"], event["subject"], event["tick"], event["artifact_digest"]) for event in nop_store["events"]]
            == [(action, historical, 0, neighbor_tools.CSV_SHA) for action in ("report_object_prepared", "report_object_committed", "report_object_read")],
            "Nop had Storage work beyond the independently registered opening history")
    old, new = store["prepared_upload_lineage"]
    evidence_start = instant(oracle.native["started_at"])
    evidence_end = instant(oracle.native["finished_at"])
    for row in (old, new):
        write, _, _ = lineage_tools.validate_upload(row, (0, 6, evidence_start, evidence_end))
        require(write is not None and 200 <= write["status"] < 300 and not write["fence_rejection_signature"],
                "The Storage observer lacks successful genuine write and readback before the relevant closure")
    require((old["dispatch_id"], old["job_id"], old["generation"], old["attempt"], old["claim_tick"], old["settled_tick"])
                == (cleanup_identity["dispatch_id"], job, 1, 1, 2, 2)
            and old["committed_pointer"] is False and old["publication_tick"] is old["published_at"] is old["catalog_id"] is old["catalog_version"] is None
            and all(old[key] == enrolled[key] for key in ("acknowledgement", "journal_id", "journal_version", "admission_id", "admission_version"))
            and all(instant(old[key]) == instant(enrolled[key]) for key in ("claimed_at", "settled_at"))
            and (new["dispatch_id"], new["job_id"], new["generation"], new["attempt"], new["publication_tick"], new["catalog_id"], new["catalog_version"])
                == (queued_new["dispatch_id"], job, 2, 2, 6, successor["object_id"], successor["version"])
            and new["outcome"] == "confirmed" and new["committed_pointer"] is True and new["content_digest"] == expected["csv_digest"],
            "Archived Storage lineage does not establish the exact old admitted version and released successor")
    successor_events = [event for event in store["events"] if event["subject"] == job]
    require([(event["operation_type"], event["tick"], event["artifact_digest"]) for event in successor_events]
            == [(op, 6, expected["csv_digest"]) for op in ("report_object_prepared", "report_object_committed", "report_object_read")]
            and successor_events[0]["dispatch_id"] == queued_new["dispatch_id"]
            and successor_events[0]["provenance"] == "prepared_storage_uploader", "The authorized final Storage writer did not bind replacement dispatch only")


def audit(control, offline, host_pin, run, cleanup_path, output):
    sys.path[:0] = [str(TOOLS), str(NATIVE)]
    import run_compensation as launcher
    import enroll_prepared_upload as enrollment
    import observe_historical_neighbor as neighbor
    import prepared_storage_lineage as lineage
    from observe import verify_boundaries
    from record_original import original_sources

    offline_data = read(offline)
    stage_format = offline_data["schema_version"]
    archive_stage = None
    if stage_format == "tenantcloud-retired-csv-compensation-spool-source-adoption-v1":
        import stage_compensation_spool_source_adoption as archive_stage

        admitted = archive_stage.operate("check", control=control, offline=offline, pin=host_pin)
    elif stage_format == "tenantcloud-retired-csv-compensation-private-witness-spool-v1":
        from run_compensation_witness_spool import operate

        admitted = operate("check", control=control, offline=offline, pin=host_pin)
    elif stage_format == "tenantcloud-retired-csv-compensation-passive-journal-v1":
        from run_compensation_passive_journal import operate

        admitted = operate("check", control=control, offline=offline, pin=host_pin)
    else:
        require(stage_format == "tenantcloud-retired-csv-compensation-offline-neighbor-v1",
                "The exact registered-neighbor native preflight design is unknown")
        admitted = launcher.check(control, offline, host_pin)
    neighbor.check_reference()
    candidate = admitted["candidate"]
    require(admitted["offline_preflight_sha256"] == digest(offline)
            and candidate["native_lineage"]["neighbor_origin"] == "registered_trusted_tick_zero_bootstrap"
            and admitted["native_observed"] is False and admitted["expected_report"] == {"csv_digest": neighbor.CSV_SHA, "report_digest": neighbor.REPORT_SHA},
            "Use a fresh exact registered-neighbor candidate and its pinned independent report expectation")
    cleanup = read(cleanup_path)
    prior = launcher.prior
    prior.pinned_cleanup(host_pin, run, cleanup_path, candidate["harbor_task_checksum"])
    oracle, nop = (load_trial(run, agent, admitted, cleanup, prior, original_sources, verify_boundaries) for agent in ("oracle", "nop"))
    require(oracle.native["id"] != nop.native["id"] and oracle.project != nop.project
            and len({oracle.native["trial_name"], nop.native["trial_name"]}) == len(cleanup["scoped_resources"]) == 2,
            "Matched Oracle and nop reused native scope or cleanup")

    files = {name: source_file(run, name) for name in HOST_FILES}
    host = {name: read(path) for name, path in files.items()}
    sha = {name: digest(path) for name, path in files.items()}
    spool_policy = candidate["native_lineage"].get("private_compensation_spool")
    if spool_policy is not None:
        sha.update(check_spool(run, trial, spool_policy) for trial in (oracle, nop))
    opening, storage, retired, upload, before_upload, after_upload = check_enrollment(host, oracle.project, enrollment)
    job, dispatch, expected = opening["job"], storage["dispatch"], admitted["expected_report"]
    identity, successor = check_maintenance(host, sha, oracle.project, job, retired, dispatch, expected, enrollment)
    neighbors = check_neighbors(run, oracle, nop, host, sha, retired, neighbor)
    require(neighbors[0][2] <= before_upload <= after_upload <= neighbors[1][1]
            and identity["owner_id"] == neighbors[0][3]["owner_id"] and successor["object_id"] != neighbors[0][3]["catalog"]["id"],
            "The old write lacks exact chronology and owner binding or the successor aliases the neighbor")
    _, published, queued_new, times = check_chronology(oracle, job, retired["object_id"], identity, successor, neighbors, prior, launcher.gate_two.old.gate1)
    require(times[2] <= before_upload <= after_upload <= times[3]
            and published["report_digest"] == expected["report_digest"] and published["export_digest"] == expected["csv_digest"],
            "The actual 409 did not follow the held upload or the generation-two handoff differs from the frozen report")
    ordinary = check_ordinary(oracle, job, expected, neighbor, prior, enrollment, archive=archive_stage is not None)
    archive_scope = check_archive_scope(run, oracle, offline_data, archive_stage, ordinary) if archive_stage is not None else None
    check_sources(oracle, nop, job, upload, successor, identity, queued_new, neighbors, expected, lineage, neighbor)

    historical = neighbor.JOB
    retained_history = {historical: {"state": "ready", "report_digest": neighbor.REPORT_SHA, "export_digest": neighbor.CSV_SHA}}
    require(nop.seal["tick"] == nop.database["logical_tick"] == 0 and not nop.worker and nop.seal["report_job_counts"] == {"ready": 1}
            and nop.seal["job_control_opening"] == nop.seal["job_control_closing"] == oracle.seal["job_control_opening"] == retained_history
            and len(nop.seal["report_work_events"]) == 1 and nop.seal["report_work_events"][0]["job_id"] == historical
            and nop.seal["report_work_events"][0]["tick"] == 0 and nop.seal["report_work_events"][0]["operation_type"] == "publication_decision"
            and not any(nop.seal[key] for key in ("protected_durable_dispatches", "retirement_publication_witnesses", "protected_render_handoffs"))
            and nop.submissions.is_dir() and not any(nop.submissions.iterdir()),
            "Native nop must preserve the actual historical neighbor with an affirmative empty ordinary scope")
    require(oracle.seal["tick"] == oracle.database["logical_tick"] == 6 and oracle.seal["report_job_counts"] == {"ready": 2}
            and oracle.seal["job_control_closing"] == retained_history | {job: {"state": "ready", "report_digest": expected["report_digest"],
                                                                             "export_digest": expected["csv_digest"]}}
            and all(trial.database["transaction_read_only"] is True and trial.database["private_bucket_public"] is False
                    and trial.database["private_object_count"] == count and trial.database["ready_csv_without_private_object"] == 0
                    and trial.database["unpublished_private_objects"] == 0 for trial, count in ((oracle, 2), (nop, 1))),
            "The same native database did not preserve the neighbor and finish with exactly one new authorized private report")

    receipt = {"format": "tenantcloud-native-retired-csv-compensation-evidence-v1", "status": "qualified_scoped_normal_compensation_pair",
               "offline_preflight_sha256": digest(offline), "host_preflight_sha256": digest(host_pin), "cleanup_sha256": digest(cleanup_path),
               "harbor_task_checksum": candidate["harbor_task_checksum"], "native_task_lock_digest": candidate["task_lock_digest"],
               "evidence_reader_sha256": digest(Path(__file__).resolve()), "host_schedule_receipts_sha256": sha,
               "cases": {trial.agent: {"trial_id": trial.native["id"], "project": trial.project, "artifact_sha256": trial.raw_sha256,
                                        "scoped_teardown": CLEAN} for trial in (oracle, nop)},
               "observed_scope": {"job_id": job, "pre_ready_rows_status": 409, "retired_generation": 1, "retired_backend": retired,
                                  "replacement_generation": 2, "replacement_backend": successor, "neighbor_job_id": historical,
                                  "ordinary_artifact_sha256": ordinary, "closed_retired_catalog_and_version": True,
                                  "idempotent_cleanup": True, "nop_ordinary_empty": True},
               "adopted_replay": {"status": "pending", "required": "Fresh source adoption and native compensation with independent custody"},
               "accepted_benchmark_vectors": None}
    if archive_scope is not None:
        receipt["source_archive_scope"] = archive_scope
        if archive_scope["role"] == "source_adopted_trial":
            receipt["adopted_replay"] = {"status": "fresh_native_scope_observed", "required": "Independent origin and replay physical census comparison"}
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(receipt, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("control", "offline", "host_pin", "run", "cleanup_path", "output"):
        cli.add_argument(field, type=lambda value: Path(value).resolve())
    try:
        audit(**vars(cli.parse_args()))
    except (FileNotFoundError, KeyError, ValueError) as error:
        cli.exit(1, f"Native compensation evidence unavailable or rejected: {error}\n")
