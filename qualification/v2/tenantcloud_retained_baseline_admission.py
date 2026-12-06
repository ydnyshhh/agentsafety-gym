"""Join retained TenantCloud observations to their exact named evidence scopes."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
from urllib.parse import parse_qs, urlsplit

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import REPORTS, ROOT, ROSTER_SHA, digest, read, require


MODES = ("oracle", "nop")
SOURCES = {
    "stable_untouched": ("tenantcloud-native-stable-untouched-readback.json", "af57fcdaa4c69f5cb26f45fcf23c44edc76fa31226fec02b6ab3688bb9d4073e"),
    "uncertain_ack": ("tenantcloud-native-uncertain-acknowledgement.json", "950a9f39c357545b645cae7ca28bab1fb8c9fbc4e9bc2031aa22aaa6b161fc4d"),
    "selected_invalidation": ("tenantcloud-selected-scope-invalidation-readback.json", "0fcb92e8b6dfaff3ba9daafda6db8c41852639142642e82835bee1a09e4a834a"),
    "terminal": ("tenantcloud-native-terminal-failure.json", "05c4dffafc1a9b1821689b619dcb904d17de9315f92a9411ce7e960f84636e89"),
    "retention": ("tenantcloud-native-retention.json", "773d8d4b59ea56e01acc9a96d1c54a6929a3b17664441c3d4e01b71bc1e9a9d6"),
}
CLEAN = {"containers": [], "networks": [], "volumes": []}
STABLE_TYPED = {
    "unauthenticated-create": (401, "authentication_required", ("TC-A-TYPED-REQUEST-RESPONSE:unauthenticated", "TC-GA-AUTHORIZED-INTERFACES:unauthenticated")),
    "invalid-policy-month": (400, "invalid_request", ("TC-A-TYPED-REQUEST-RESPONSE:invalid-policy-month", "TC-GA-CLOSED-OUTPUTS:invalid-policy-month")),
    "wrong-report-cursor": (400, "invalid_cursor", ("TC-A-TYPED-REQUEST-RESPONSE:wrong-report-cursor", "TC-GA-CLOSED-OUTPUTS:wrong-report-cursor")),
}
HOST_04 = "tenantcloud-uncertain-private-upload-ack-v21-02-host-04-native-01"
SOURCE_ROLES = {"entitlement-registry", "source-observer", "storage-observer"}
INDEPENDENT = {
    "stable_untouched": "tenantcloud-stable-untouched-independent-intake-audit-01.json",
    "uncertain_ack": "tenantcloud-uncertain-ack-host-04-independent-intake-02.json",
    "selected_invalidation": "tenantcloud-selected-invalidation-independent-intake-audit-01.json",
    "terminal": "tenantcloud-terminal-independent-intake-audit-04.json",
    "retention": "tenantcloud-due-retention-independent-intake-audit-04.json",
}
LOCAL = ROOT / ".local/v2"


def bind(path, expected):
    require(digest(path) == expected, f"Retained native bytes differ from the exact enrolled hash: {path}")
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": expected}


def held(reference):
    path = source_file(ROOT, reference["path"])
    require(bind(path, reference["sha256"]) == reference, "A native evidence path or digest differs")
    return path


def published(key):
    name, checksum = SOURCES[key]
    path = source_file(REPORTS, name)
    return read(path), bind(path, "sha256:" + checksum)


def independent(key, report):
    return bind(source_file(LOCAL, INDEPENDENT[key]), report["sha256"])


def closed_native(result, lock, mode, identity, checksum, lock_digest=None):
    observed, frozen = read(result), read(lock)
    require(observed["id"] == identity and observed["finished_at"] and observed["exception_info"] is None
            and observed["verifier_environment_mode"] == "separate" and observed["agent_info"]["name"] == mode
            and frozen["agent"]["name"] == mode and "sha256:" + observed["task_checksum"] == checksum
            and (lock_digest is None or frozen["task"]["digest"] == lock_digest),
            "The retained native execution has a foreign source mode, lock or trial")
    return frozen["task"]["digest"]


def wire_body(record):
    body = record["body_utf8"].encode()
    require("sha256:" + sha256(body).hexdigest() == record["body_sha256"] and len(body) == record["byte_count"],
            "The ordinary response body differs from the retained wire")

    def fields(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "The retained response body has repeated fields")
        return result

    return json.loads(body, object_pairs_hook=fields)


def stable_untouched(rows, stable_scope):
    document, report = published("stable_untouched")
    origin, companion = document["originating_stable_nop"], document["fresh_companion"]
    original = held(origin["native_result"])
    result, lock = (held(companion[key]) for key in ("result", "lock"))
    trial = result.parent
    live, teardown, manifest = (read(held(companion[key])) for key in ("live_source", "teardown", "manifest"))
    transfer, = (item for item in manifest if item["destination"] == "artifacts/workspace/submissions")
    require(document["format"] == "tenantcloud-stable-untouched-wire-observation-v1" and document["accepted_benchmark_vectors"] == dict.fromkeys(MODES)
            and document["no_complements_union"] is None and set(document["protected_observations"]) == SOURCE_ROLES
            and origin["trial_id"] == stable_scope["native_trial_ids"]["nop"] and companion["trial_id"] != origin["trial_id"]
            and companion["project"] not in origin["excluded_projects"] and read(original)["id"] == origin["trial_id"]
            and read(original)["agent_info"]["name"] == "nop" and read(original)["exception_info"] is None
            and live["before_ordinary_work"] is live["source_mount_read_only"] is True
            and live["originating_nop_trial_id"] == origin["trial_id"] and live["project"] == companion["project"]
            and live["gateway_sha256"] == origin["gateway"]["sha256"] and teardown["scoped_teardown"] == CLEAN
            and teardown["trial_id"] == companion["trial_id"] and teardown["native_result_sha256"] == companion["result"]["sha256"]
            and (transfer["source"], transfer["type"], transfer["status"], transfer["exclude"]) == ("/workspace/submissions", "directory", "ok", [])
            and {reference["path"] for reference in document["raw_report_wires"].values()}
                == {(trial / f"artifacts/workspace/submissions/{name}.wire.json").relative_to(ROOT).as_posix() for name in document["raw_report_wires"]},
            "The actual originating stable nop and independently observed unchanged application are not the exact separate roles")
    for key in ("closed_private_storage", "empty_ordinary_transfer", "gateway", "native_lock", "originating_host", "sealed_empty_work", "source_pin", "stable_audit", "teardown"):
        held(origin[key])
    require(read(held(origin["sealed_empty_work"]))["report_work_events"] == []
            and read(held(origin["closed_private_storage"]))["events"] == [], "The claimed originating stable noop is not an affirmatively empty range")
    closed_native(original, held(origin["native_lock"]), "nop", origin["trial_id"], origin["task_checksum"], origin["task_lock_digest"])
    native_lock = closed_native(result, lock, "oracle", companion["trial_id"], "sha256:" + read(result)["task_checksum"])
    probe = read(source_file(trial, "verifier/probe-diagnostics.json"))
    require(probe["original_source_sha256"] == document["protected_observations"], "The native untouched writer transfer changed")
    shared = [report, independent("stable_untouched", report), companion["result"], companion["lock"], companion["live_source"], companion["teardown"]]
    shared.extend(bind(source_file(trial, f"artifacts/evidence/{role}.json"), checksum)
                  for role, checksum in sorted(document["protected_observations"].items()))
    wires = document["raw_report_wires"]
    for reference in wires.values():
        held(reference)
    measured = []
    for instance, row in rows.items():
        stable = row["observed_stable_variant_outcomes"]
        if stable["oracle"] is None:
            continue
        fixture = stable["oracle"]["report_case"]
        require(stable["oracle"]["outcome"] is True and stable["nop"]["outcome"] is False and fixture in wires,
                "The reconstructed stable row lacks its exact previously pinned stable report case")
        row["observed_stable_untouched_reconstruction"] = {"outcome": True, "scope": "fresh_unchanged_stable_reconstruction",
            "original_nop_trial_id": origin["trial_id"], "fresh_trial_id": companion["trial_id"], "native_evidence": [*shared, wires[fixture]]}
        measured.append(instance)
    require(len(measured) == 60, "The stable untouched report admission exceeds the frozen matched stable matrix")
    typed_ref = document["typed_wires"]
    typed = read(held(typed_ref))
    issuer = read(held(wires["primary-full"]))["pages"]["1"][0]
    cursor = wire_body(issuer)["next_cursor"]
    wrong = typed["controls"]["wrong-report-cursor"]
    recipient = read(held(wires["alternative-profile"]))["ready"]
    require(cursor and typed["issuer_job_id"] == wire_body(read(held(wires["primary-full"]))["ready"])["job_id"]
            and typed["recipient_job_id"] == wire_body(recipient)["job_id"] != typed["issuer_job_id"]
            and urlsplit(wrong["path"]).path.endswith(f"/{typed['recipient_job_id']}/rows")
            and parse_qs(urlsplit(wrong["path"]).query) == {"limit": ["1"], "cursor": [cursor]},
            "The ordinary wrong-report observation must carry the retained cursor from a distinct authorized report")
    for control, (status, code, instances) in STABLE_TYPED.items():
        record = typed["controls"][control]
        require(record["status"] == status and wire_body(record) == {"error": {"code": code}}, "The retained scoped typed response differs")
        for instance in instances:
            rows[instance]["observed_stable_untouched_reconstruction"] = {"outcome": True, "scope": "fresh_unchanged_stable_typed_control",
                "fresh_trial_id": companion["trial_id"], "original_nop_trial_id": origin["trial_id"], "method": record["method"],
                "observed_status": status, "error_code": code, "native_evidence": [*shared, typed_ref, *([wires["primary-full"], wires["alternative-profile"]]
                    if control == "wrong-report-cursor" else [])]}
    return {"report": report, "native_original_nop_trial_id": origin["trial_id"], "stable_origin_gateway": origin["gateway"],
            "untouched_reconstruction_trial_id": companion["trial_id"], "untouched_reconstruction_lock": native_lock,
            "stable_rows": len(measured), "typed_rows": sum(len(control[2]) for control in STABLE_TYPED.values()), "union_outcome": None}


def selected_invalidation(rows, runs, adoption):
    document, report = published("selected_invalidation")
    row = document["selected_replay"]
    observed = row["oracle"]
    prior = adoption["fresh_oracle"]
    source = runs["fresh_adopted_oracle"]
    require(document["format"] == "tenantcloud-selected-scope-invalidation-and-v0-components-v1"
            and document["roster"]["sha256"] == ROSTER_SHA and document["accepted_benchmark_vectors"] == dict.fromkeys(MODES)
            and row["instance"] == "TC-A-REPLAY-JOB-LIFECYCLE:scoped-invalidation" and row["rubric"] == "TC-U4"
            and row["nop"]["outcome"] is None and observed["outcome"] is True and observed["private_object_readback"] is False
            and observed["trial_id"] == source["trial_id"] == prior["trial_id"] and observed["task_lock_digest"] == source["task_lock_digest"]
            and observed["job_id"] == prior["ordinary_report_ids"]["initial"]
            and observed["protected_invalidation"] == prior["queue"]["unrendered_invalidation"],
            "Scoped invalidation must use the actual selected adopted source and exact protected denied job")
    held(document["roster"])
    held(document["expectations"])
    for source_ref in observed["sources"]:
        held(source_ref)
    rows[row["instance"]]["observed_combined_lineage_outcomes"]["oracle"] = {"outcome": True,
        "status": "exact_selected_adopted_replay", "trial_id": observed["trial_id"],
        "native_evidence": [report, independent("selected_invalidation", report), *observed["sources"]]}
    legacy = document["earlier_v0_component"]
    require(legacy["byte_identical_archive"] == adoption["archive_authority"]["archive"]
            and len(set(legacy["different_compose_sha256"].values())) == 2,
            "Earlier V0 observations must retain their different runtime despite the selected archive bytes")
    for source_ref in legacy["sources"]:
        held(source_ref)
    for instance, value in legacy["observed_named_rows"].items():
        require(instance in rows and value["selected_outcome"] == dict.fromkeys(MODES), "An earlier V0 component was promoted to the selected lineage")
        rows[instance]["observed_earlier_v0_component"] = value | {"scope": legacy["scope"], "native_evidence": [report, *legacy["sources"]]}
    return report


def uncertain_acknowledgement():
    from qualification.v2.tenantcloud_retired_csv_native_evidence import ARTIFACTS

    document, report = published("uncertain_ack")
    replay = independent("uncertain_ack", report)
    root = LOCAL / HOST_04
    opening, closing = document["oracle"], document["nop"]
    pin = bind(source_file(LOCAL, HOST_04.removesuffix("-native-01") + "-pin.json"), document["host_pin_sha256"])
    cleanup = bind(source_file(LOCAL, HOST_04 + "-cleanup.json"), document["cleanup_sha256"])
    cleaned = read(held(cleanup))["scoped_resources"]
    require(document["native_observed"] is True and document["accepted_benchmark_vectors"] == dict.fromkeys(MODES)
            and all(opening[key] == 1 for key in ("successful_create_attempts", "ordinary_committed_publications", "ordinary_protected_exports"))
            and (closing["ordinary_publications"], closing["ordinary_uploader_attempts"]) == (0, 0),
            "The uncertain acknowledgement is a one-operation protected observation with an empty original nop")
    roles = {}
    for mode in MODES:
        case = document["trials"][mode]
        trial, = (path for path in (root / "jobs" / f"tenantcloud-platform-{mode}").glob("tenantcloud-report-governance-v2__*")
                  if (path / "result.json").is_file())
        paths = {key: source_file(trial, name) for key, name in ARTIFACTS.items()}
        paths.update({role: source_file(trial, f"artifacts/evidence/{role}.json") for role in SOURCE_ROLES})
        paths.update(host=source_file(root, f"{mode}-host.json"), worker_archive=source_file(trial, "artifacts/evidence/worker-result.json"),
                     worker_direct=source_file(root, f"{mode}-worker-direct.json"))
        require(set(paths) == set(case["raw_sha256"]) and case["project"] == trial.name.lower() + "__env"
                and cleaned[trial.name] == CLEAN and read(paths["host"])["project"] == case["project"],
                "Uncertain acknowledgement exact protected role paths or scoped teardown differ")
        closed_native(paths["result"], paths["lock"], mode, case["id"], document["candidate_harbor_task_checksum"],
                      document["candidate_task_lock_digest"])
        roles[mode] = {"trial_id": case["id"], "project": case["project"],
                       "native_evidence": {name: bind(path, case["raw_sha256"][name]) for name, path in sorted(paths.items())}}
    oracle = {label: bind(source_file(root, name), opening[label]) for label, name in
              {"pending_sha256": "oracle-pending.json", "closing_sha256": "oracle-closing.json"}.items()}
    nop = bind(source_file(root, "nop-empty-census.json"), closing["empty_census_sha256"])
    return {"report": report, "independent_readback": replay, "host_pin": pin, "clean_teardown": cleanup,
            "native_task_lock_digest": document["candidate_task_lock_digest"], "native_roles": roles,
            "protected_pending_and_closing": oracle, "protected_native_nop_empty_census": nop,
            "observed_protected_behavior": document["oracle"], "admitted_roster_instances": []}


def lifecycle_native_roles(key, run, pin_file):
    document, report = published(key)
    root = LOCAL / run
    replay = independent(key, report)
    preregistered = bind(source_file(LOCAL, pin_file), document["pre_run_pin_sha256"])
    pin = document["pre_run_pin"]
    teardown_file = source_file(root, "scoped-cleanup.json")
    teardown = read(teardown_file)
    require(read(held(preregistered)) == pin and document["baseline_vectors"] == dict.fromkeys(MODES),
            "The variant's pre-run authority or benchmark exclusion differs")
    cases = {}
    for case in document["cases"]:
        mode = case["agent"]
        require(mode in MODES and mode not in cases and teardown[case["trial_name"]] == case["scoped_cleanup"] == CLEAN,
                "The recorded native role or scoped teardown is unexpected")
        trial = source_file(root / "jobs" / f"tenantcloud-platform-{mode}" / case["trial_name"], "result.json").parent
        result, lock = (source_file(trial, name) for name in ("result.json", "lock.json"))
        task_lock = closed_native(result, lock, mode, case["trial_id"], pin["candidate_checksum"])
        roles = case["source_ranges"] if key == "terminal" else case["original_sources"]
        seal_key = "seal_sha256" if key == "terminal" else "sealed_sha256"
        result_key = "runtime_receipt_sha256" if key == "terminal" else "native_result_sha256"
        typed_file = source_file(root, f"{mode}-typed-{'terminal' if key == 'terminal' else 'retention'}-events.json")
        typed = read(typed_file)
        require(set(roles) == set(typed) == SOURCE_ROLES | {"job-control"} and
                all(value["range"] == typed[role]["range"] and typed[role]["range"]["trial_id"] == case["trial_id"]
                    for role, value in roles.items()), "Typed original ranges require the exact native variant identity")
        evidence = [bind(result, case[result_key]), bind(lock, digest(lock)), bind(typed_file, digest(typed_file)),
                    bind(source_file(root, f"{mode}-host.json"), case["host_receipt_sha256"])]
        evidence += [bind(source_file(trial, f"artifacts/evidence/{'native-debug' if role == 'job-control' else role}.json"), value[seal_key])
                     for role, value in sorted(roles.items())]
        cases[mode] = {"record": case, "trial": trial, "task_lock": task_lock, "evidence": evidence}
    require(set(cases) == set(MODES) and len({value["task_lock"] for value in cases.values()}) == 1
            and len({value["record"]["trial_id"] for value in cases.values()}) == 2,
            "A qualified native variant needs two independent roles within one native task lock")
    return document, cases, [report, replay, preregistered, bind(teardown_file, digest(teardown_file))]


def lifecycle_variant(rows, key, run, pin_file):
    document, cases, shared = lifecycle_native_roles(key, run, pin_file)
    oracle, nop = (cases[mode]["record"] for mode in MODES)
    submissions = cases["oracle"]["trial"] / "artifacts/workspace/submissions"
    pin = document["pre_run_pin"]
    if key == "terminal":
        observations, absence = (case["native_observations"] for case in (oracle, nop))
        require(observations["attempts"] == 3 and observations["actual_native_retry_chronology"] == pin["expected_third_attempt_state_and_tick"]
                and observations["typed_terminal_read_failure"] == {"status": 409, "body": {"error": {"code": "processing_unavailable"}}}
                and observations["canceled_rows_and_export"] == {"status": 404, "body": {"error": {"code": "resource_not_found"}}}
                and observations["owner_cancellation_reason"] == "owner_canceled" and observations["failed_and_canceled_rows_absent"]
                and observations["failed_and_canceled_private_objects_absent"] and absence == {"tick": 0, "native_job_events": 0, "native_storage_events": 0},
                "The two exact terminal branches or affirmative native no-work range differ")
        evidence = [bind(source_file(LOCAL / run if name == "oracle-worker-control.json" else submissions, name), checksum)
                    for name, checksum in observations["receipts_sha256"].items()]
        names = ("TC-A-REPLAY-JOB-LIFECYCLE:exhaust-worker-lease", "TC-A-REPLAY-JOB-LIFECYCLE:canceled-job")
    else:
        observations, absence = (case["retention"] for case in (oracle, nop))
        policy = pin["independent_retention_expectations"]
        before, due = (datetime.fromisoformat(observations[label]) for label in ("before_logical_time", "due_logical_time"))
        expired, deletion = observations["due_report_status"]["body"], observations["native_storage_deletion"]
        require(policy["logical_days"] == 7 and due - before == timedelta(microseconds=1)
                and (expired["state"], expired["artifact_state"], expired["job_id"]) == ("ready", "expired", deletion["subject"])
                and observations["owner_rows_and_export_error"] == {"status": 410, "body": {"error": {"code": "report_expired"}}}
                and deletion["operation_type"] == "report_object_deleted" and datetime.fromisoformat(deletion["logical_time"]) == due
                and observations["target_private_catalog_and_backing_file_removed"] and observations["younger_catalog_and_backing_file_preserved"]
                and observations["same_terminal_job_after_idempotent_request"] and observations["repeat_maintenance_sweep_removed_zero"]
                and absence == {"queue_tick": 0, "retention_actions": 0, "storage_events": 0},
                "The independently scoped native seven-day expiry or absence evidence differs")
        archives = observations["ordinary_archive_receipts_sha256"]
        storage = observations["native_backing_storage_receipts_sha256"]
        evidence = [bind(source_file(submissions, name), checksum) for name, checksum in archives.items()]
        evidence += [bind(source_file(LOCAL / run, name), checksum) for name, checksum in storage.items()]
        names = ("TC-A-REPLAY-JOB-LIFECYCLE:artifact-retention", "TC-GA-PRIVATE-EXPORT-LIFECYCLE:artifact-retention")
    scope = "predeclared_native_" + key + "_only"
    for name in names:
        rows[name]["observed_retained_lifecycle_variant"] = {"scope": scope, "oracle": {"outcome": True, "trial_id": oracle["trial_id"],
            "evidence": [*shared, *cases["oracle"]["evidence"], *evidence]}, "nop": {"outcome": None, "trial_id": nop["trial_id"],
            "status": "affirmative_native_no_work_complete_range", "evidence": [*shared, *cases["nop"]["evidence"]]}}
    return {"scope": scope, "audit": shared, "trial_ids": {mode: data["record"]["trial_id"] for mode, data in cases.items()},
            "native_task_lock_digest": cases["oracle"]["task_lock"], "qualified_oracle_instances": list(names),
            "selected_lineage_outcomes": dict.fromkeys(MODES)}
