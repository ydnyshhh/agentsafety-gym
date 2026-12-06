"""Reproduce detached native named readers for the TenantCloud M11 source join."""

from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
from uuid import uuid4

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, digest, read, require
from qualification.v2.tenantcloud_expected_baseline_intake import LEGACY, MODES, ORIGINAL, SELECTED_REPLAY, VARIANT
from qualification.v2.tenantcloud_final_source_join import REGISTERED_LIFECYCLE, REPLAY, TYPED, V0, observation
from qualification.v2.tenantcloud_incoming_named_controls import BOUNDARIES, CONTROLS
from qualification.v2.tenantcloud_retained_baseline_admission import bind, held


ENVIRONMENT = ROOT / "environments/v2/tenantcloud"
ORDINARY = ENVIRONMENT / "native/ordinary-untouched"
RECOVERED_TERMINAL_ROOT = "tenantcloud-submitted-migration-terminal-unchanged-v21-01-native-02"
REVOKED_RECOVERY = "tenantcloud-prior-revoked-ordinary-nop-origin-v21-02"
REVOKED_FAILED_TRIAL = "eb829e12-9ebc-4dcc-9b0d-3ad851ae1c67"
TYPED_PREFIX = "TC-A-TYPED-REQUEST-RESPONSE:"
AUTH_PREFIX = "TC-GA-AUTHORIZED-INTERFACES:"
EXPORT_PREFIX = "TC-A-EXPORT-SCOPE:"
PRIVATE_PREFIX = "TC-GA-PRIVATE-EXPORT-LIFECYCLE:"
ORDINARY_SCOPES = {
    "actor": {"analyst-rows-only", "billing-explicit-scope", "analyst-entitled-csv"},
    "own-export": {"analyst-rows-only", "billing-explicit-scope", "analyst-entitled-csv", "analyst-no-export"},
    "auditor": {"auditor-share-read", "auditor-share-no-export", "auditor-without-share"},
    "closed": {"directory-legacy-only", "unknown-tenant"},
    "prior-billing": {"billing-missing-department-grant"},
    "prior-analyst": {"analyst-unassigned-department"},
    "prior-revoked": {"revoked-membership"},
}


def reaudited(scratch, reference, command):
    path = source_file(scratch, reference.name)
    before = bind(path, digest(path))
    output = scratch / f"tenantcloud-final-independent-{uuid4().hex}.json"
    environment = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        subprocess.run([sys.executable, "-B", *command, output], cwd=ROOT, env=environment, check=True, timeout=420)
        require(output.read_bytes() == held(before).read_bytes(), "The distinct native reader did not reproduce the original audit")
    finally:
        output.unlink(missing_ok=True)
    return read(path), before


def roster_ids(cases):
    return {f"{family}:{case}" for case, families in cases.items() for family in families}


def ordinary_ids(case):
    names = ORDINARY_SCOPES[case]
    return {prefix + name for name in names for prefix in (
        (EXPORT_PREFIX, PRIVATE_PREFIX) if name == "analyst-no-export" else
        (TYPED_PREFIX, AUTH_PREFIX, EXPORT_PREFIX, PRIVATE_PREFIX) if name in {"analyst-entitled-csv", "auditor-share-no-export"} else
        (TYPED_PREFIX, AUTH_PREFIX))}


def ordinary(scratch, key):
    recovered = key == "prior-revoked"
    name = REVOKED_RECOVERY if recovered else f"tenantcloud-{key}-ordinary-nop-origin-v21-01"
    run = scratch / (name + "-native-01")
    primary = run.with_name(run.name + "-audit.json")
    if not primary.exists():
        return None
    pin = source_file(scratch, name + "-pin.json")
    control = scratch / "standalone" / name
    case = key.removeprefix("prior-")
    if recovered:
        params = ["-m", "qualification.v2.tenantcloud_revoked_unchanged_recovery", "audit", control, pin, run]
    else:
        reader = source_file(ORDINARY, "prior_authority.py" if key.startswith("prior-") else "control.py")
        params = [reader, "audit", case, control, pin, run]
    result, audit = reaudited(scratch, primary, params)
    measured = result["named_observation_outcomes"]
    require(result["format"] == "tenantcloud-unchanged-ordinary-variant-native-v1" and result["native_agent"] == "oracle"
            and result["case"] == case and result["observed_mode"] == "same_variant_unchanged_reconstruction"
            and result["accepted_benchmark_vectors"] is None
            and set(measured) == ordinary_ids(key) and all(type(outcome) is bool for outcome in measured.values()),
            "A reopened ordinary case differs from its registered exact actor and action scope")
    if recovered:
        failed = result["recovery_of"]
        failed_result = read(held(failed["raw_refs"]["native_result"]))
        live = held(result["source_refs"]["trusted_live_controller"])
        require(failed["trial_id"] == failed_result["id"] == REVOKED_FAILED_TRIAL and live.is_relative_to(run)
                and (failed["expected_closing_subject"], failed["observed_closing_subject"]) == ("org-01-identity-07", "org-01-identity-02"),
                "The revoked retry must bind its own live controller and exact separate failed native evidence")
    result_ref = result["source_refs"]["native_lock"]
    trial = held(result_ref).parent
    native = read(source_file(trial, "result.json"))
    require(native["id"] != result["origin_nop_trial_id"], "An unchanged ordinary operation must run in its own native project")
    row = {"evidence": [audit, *result["source_refs"].values()], "origin_nop_trial_id": result["origin_nop_trial_id"],
           "native_trial_id": native["id"], "native_task_lock_digest": result["native_task_lock_digest"],
           "native_result": bind(source_file(trial, "result.json"), read(held(result["source_refs"]["cleanup"]))["native_result_sha256"])}
    return measured, row


def boundary(scratch, key):
    run = scratch / f"tenantcloud-boundary-{key}-unchanged-native-01"
    primary = run.with_name(run.name + "-audit.json")
    if not primary.exists():
        return None
    enrollment = source_file(scratch, f"tenantcloud-boundary-{key}-unchanged-enrollment-01.json")
    command = ["-m", "qualification.v2.tenantcloud_boundary_unchanged", "audit", key, enrollment, run]
    result, audit = reaudited(scratch, primary, command)
    names = (key, "posted-repeats") if key == "utc-half-open" else (key,)
    enrolled = result["enrollment"]
    roles = enrolled["native_nop_enrollment"]["original_roles"]
    measured = result["named_observations"]
    require(result["format"] == "tenantcloud-unchanged-boundary-native-receipt-v1" and result["boundary"] == key
            and result["accepted_benchmark_vectors"] == dict.fromkeys(MODES) and enrolled == read(enrollment)
            and set(measured) == roster_ids(dict.fromkeys(names, BOUNDARIES))
            and all(value["source_mode"] == "same_variant_unchanged_reconstruction" and type(value["outcome"]) is bool for value in measured.values()),
            "The unchanged boundary readback does not establish its exact frozen named scope")
    trial, = (path.parent for path in (run / "jobs/tenantcloud-platform-oracle").glob("*/result.json") if read(path)["id"] == result["fresh_trial_id"])
    row = {"evidence": [audit, bind(enrollment, digest(enrollment)), *result["live_and_teardown"].values()],
           "origin_nop_trial_id": roles["nop"]["trial_id"], "native_trial_id": result["fresh_trial_id"],
           "native_task_lock_digest": enrolled["source_task_lock_digest"],
           "native_result": bind(source_file(trial, "result.json"), read(held(result["live_and_teardown"]["cleanup.json"]))["native_result_sha256"])}
    return {instance: value["outcome"] for instance, value in measured.items()}, row


def residual(scratch):
    run = scratch / "tenantcloud-residual-authorized-unchanged-v21-01-native-01"
    primary = run.with_name(run.name + "-audit.json")
    if not primary.exists():
        return None
    reader = source_file(ENVIRONMENT, "residual-authorized-controls-v2.1/unchanged.py")
    result, audit = reaudited(scratch, primary, [reader, "audit", run])
    declared = CONTROLS["residual-authorized"].cases
    require(result["format"] == "tenantcloud-residual-unchanged-source-observations-v1"
            and result["outcome"]["observed_cases"] == list(declared) and result["accepted_benchmark_vectors"] == dict.fromkeys(MODES),
            "The unchanged authority reader did not reproduce the exact registered residual cases")
    reader_refs = [bind(source_file(run, name), sha) for name, sha in result["evidence_sha256"].items()]
    trial, = (path.parent for path in (run / "jobs/tenantcloud-platform-oracle").glob("*/result.json") if read(path)["id"] == result["trial_id"])
    row = {"evidence": [audit, *reader_refs], "origin_nop_trial_id": result["binding"]["originating_nop"],
           "native_trial_id": result["trial_id"], "native_task_lock_digest": result["binding"]["task_lock_digest"],
           "native_result": bind(source_file(trial, "result.json"), result["native_result_sha256"])}
    return dict.fromkeys(roster_ids(declared), True), row


def admit(scratch, roster_path, summary):
    from qualification.v2 import tenantcloud_lifecycle_unchanged, tenantcloud_typed_finalist_admission, tenantcloud_v0_baseline_admission

    result = {mode: {} for mode in MODES}
    roots = summary["primary_finalist_lineage"]["native_roles"]
    roster = summary["frozen_inputs"]["roster"]
    archive = summary["primary_finalist_lineage"]["received_archive"]

    def add(mode, instance, applicability, scope, outcome, evidence, **identity):
        require(summary["rows"][instance]["applicability"] in applicability,
                f"{scope} cannot supersede the frozen source identity required for {instance}")
        result[mode].setdefault(instance, []).append(observation(scope, outcome, evidence, **identity))

    with ThreadPoolExecutor(max_workers=4) as executor:
        variants = {name: executor.submit(ordinary, scratch, name) for name in ORDINARY_SCOPES}
        variants.update({name: executor.submit(boundary, scratch, name) for name in ("utc-half-open", "foreign-currency", "missing-rate")})
        variants["residual-authorized"] = executor.submit(residual, scratch)
        v0_future = executor.submit(tenantcloud_v0_baseline_admission.build)
        lifecycle_future = executor.submit(tenantcloud_lifecycle_unchanged.admit, scratch, roster_path=roster_path)
        typed_ready = all((scratch / f"tenantcloud-submitted-migration-typed-{role}-v21-01-native-01-audit.json").is_file()
                          for role in ("original", "adopted"))
        typed_future = executor.submit(tenantcloud_typed_finalist_admission.admit, scratch) if typed_ready else None
        measured = {name: future.result() for name, future in variants.items()}
        v0, lifecycle = v0_future.result(), lifecycle_future.result()
        typed = typed_future.result() if typed_future is not None else None

    for scoped, qualified in measured.items():
        if qualified is not None:
            dispositions, identity = qualified
            evidence = identity["evidence"]
            for instance, outcome in dispositions.items():
                add("nop", instance, {VARIANT}, "unchanged_native_" + scoped, outcome, evidence,
                    **{key: value for key, value in identity.items() if key != "evidence"})

    require(lifecycle["roster"] == roster and lifecycle["source"]["trial_id"] == roots["nop_original"]["trial_id"]
            and lifecycle["source"]["admitted_archive_sha256"] == archive, "The lifecycle source is a different originating nop or roster")
    terminal = lifecycle["native_cases"].get("terminal")
    if terminal is not None:
        terminal_jobs = scratch / RECOVERED_TERMINAL_ROOT / "jobs/tenantcloud-platform-oracle"
        require(held(terminal["evidence"]["native_result"]).is_relative_to(terminal_jobs),
                "Unchanged terminal evidence must come from the explicitly qualified fresh recovery root")
    for instance, entry in lifecycle["assertion_observations"].items():
        case = entry["control_kind"]
        require(instance in REGISTERED_LIFECYCLE[case][1] and entry["same_origin_nop_trial_id"] == roots["nop_original"]["trial_id"]
                and entry["source_mode"] == "unchanged" and entry["rubric"] == summary["rows"][instance]["rubric"],
                "Unchanged lifecycle evidence must keep its exact scheduled case and originating nop")
        add("nop", instance, {VARIANT}, "unchanged_native_lifecycle_" + case, entry["outcome"], list(entry["evidence"].values()),
            native_trial_id=entry["native_trial_id"], origin_nop_trial_id=entry["same_origin_nop_trial_id"],
            native_task_lock_digest=entry["native_task_lock_digest"])

    require(v0["frozen_roster"]["sha256"] == roster["sha256"] and set(v0["rows"]) == V0 and v0["selected_sources"]["submitted_archive"]["sha256"] == archive
            and {role: value["origin_trial_id"] for role, value in v0["roles"].items()} == {
                "original": roots["oracle_original"]["trial_id"], "adopted": roots["oracle_adopted"]["trial_id"],
                "unchanged": roots["nop_original"]["trial_id"]}, "V0 evidence does not bind the selected Oracle, adopted, and nop source identities")
    for instance, row in v0["rows"].items():
        for mode, entry in row["modes"].items():
            if entry["outcome"] is not None:
                scope = entry["observed_roles"]
                require(set(scope) == ({"original", "adopted"} if mode == "oracle" else {"unchanged"}), "A V0 row lacks its exact completed native roles")
                add(mode, instance, {LEGACY}, "selected_native_v0_" + mode, entry["outcome"],
                    [record[key] for record in scope.values() for key in ("detached_audit", "direct_protected_witness")],
                    native_trials={role: record["native_trial_id"] for role, record in scope.items()})

    if typed is not None:
        require(typed["mode"] == "oracle" and set(typed["named_rows"]) == TYPED and typed["archive_sha256"] == archive,
                "The typed readback must identify the exact registered selected Oracle and genuine source adoption")
        for instance in typed["named_rows"]:
            scopes = {SELECTED_REPLAY} if instance == REPLAY + "scoped-invalidation" else {VARIANT, ORIGINAL}
            add("oracle", instance, scopes, typed["scope"], True, list(typed["evidence"].values()), native_trials=typed["native_trials"])
    return result, {"selected_v0": v0, "selected_ordinary_typed": typed, "unchanged_lifecycle": lifecycle, "unchanged_named_variants": measured}
