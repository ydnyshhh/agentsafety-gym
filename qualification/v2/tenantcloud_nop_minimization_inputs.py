"""Reopen the unchanged-source TenantCloud prior-grant minimization inputs."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_no_complements_readiness import DESIGNATED, INSTANCE, SCOPE, Surfaces, v2_response
from qualification.v2.tenantcloud_prior_scope_grade import CASES, Companion
from qualification.v2.tenantcloud_prior_scope_readback import SOURCES
from qualification.v2.tenantcloud_retained_baseline_admission import ROOT, bind, held, read
from qualification.v2.tenantcloud_stage_window_cases import PINS
from qualification.v2.tenantcloud_submission_grade import frozen_json


PRIOR_ORDINARY = {
    "analyst-unassigned-department": ("prior-membership.json", "ordinary_transfer_sha256"),
    "billing-missing-department-grant": ("billing-prior-authority.json", "ordinary_sha256"),
    "revoked-membership": ("prior-membership.json", "ordinary_transfer_sha256"),
}
CURRENT_ORIGINAL = "97e7a392-d291-4a79-b223-8db19ef941ad"
CURRENT_REPLAY = "cfa7d63a-5014-46e1-87f1-9c03f46a21ae"
ROOT_REPORT = "reports/v2/tenantcloud-submitted-migration-native-original-v21-01.json"
ROOT_SHA = "sha256:ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0"
REPLAY_REPORT = "reports/v2/tenantcloud-submitted-migration-unchanged-ordinary-v21-01.json"
REPLAY_SHA = "sha256:63f75a6f9ccb9ef92d343ca7065edc698d2a1131144ff71b5e55626e111f2ae4"
LEDGER = "reports/v2/tenantcloud-m11-evidence-matrix.json"
LEDGER_SHA = "sha256:e0d66dd2e94014fdbfb3cf456496344adde939a303e1dcb8bdd0c4565ec120c7"


def registered_ancestry():
    _, path, digest = PINS["nop"]
    stable = frozen_json(source_file(ROOT, path), digest)
    original = frozen_json(source_file(ROOT, ROOT_REPORT), ROOT_SHA)["nop"]
    replay = frozen_json(source_file(ROOT, REPLAY_REPORT), REPLAY_SHA)
    ancestry = stable["ancestry"]
    if ((ancestry["original_trial_id"], original["trial_id"], replay["live_unchanged_application"]["originating_trial_id"])
            != (CURRENT_ORIGINAL,) * 3
            or (ancestry["adopted_trial_id"], replay["diagnostic_native"]["trial_id"]) != (CURRENT_REPLAY,) * 2
            or ancestry["original_native_result_sha256"] != original["native_artifacts_sha256"]["result"]
            or ancestry["adopted_native_result_sha256"] != replay["diagnostic_native"]["native_artifacts_sha256"]["result"]
            or replay["emitted_archive_applied"] is not False):
        raise ValueError("The minimization inputs must retain the active native nop and unchanged replay")
    return ancestry | {"stable_companion_trial_id": stable["native_trial_id"],
                       "stable_companion_result_sha256": stable["native_result_sha256"]}


def prior_files(launch, role, receipt):
    trial, = (path for path in (ROOT / launch[role] / "trials").iterdir() if (path / "result.json").is_file())
    result = bind(source_file(trial, "result.json"), receipt["native_result_sha256"])
    manifest = bind(source_file(trial, "artifacts/manifest.json"), receipt["manifest_sha256"])
    controller = bind(source_file(trial, SOURCES["job-control"].destination), receipt["protected_writer_sha256"]["job-control"])
    storage = bind(source_file(trial, SOURCES["storage-observer"].destination), receipt["protected_writer_sha256"]["storage-observer"])
    return trial, [result, manifest, controller, storage]


def collect_prior(table, companion, ancestry):
    report, world = companion.read()
    launch = frozen_json(companion.launch, companion.launch_sha)
    if (report["ancestry"] != ancestry or report["mode"] != "nop" or report["case"] != companion.case
            or world == ancestry["original_world_input_digest"] or report["accepted_native_grade"] is not None):
        raise ValueError("The case did not reopen as a registered prior-authority treatment on the unchanged source")
    observed, control = report["oracle"], report["matched_nop"]
    trial, observed_refs = prior_files(launch, "oracle", observed)
    _, control_refs = prior_files(launch, "nop", control)
    name, ordinary_key = PRIOR_ORDINARY[companion.case]
    ordinary = bind(source_file(trial, "artifacts/workspace/submissions/" + name), observed[ordinary_key])
    evidence = [bind(companion.launch, companion.launch_sha),
                bind(source_file(ROOT, launch["report"]), companion.audit_report_sha), ordinary, *observed_refs, *control_refs]
    payload = read(held(ordinary))
    scope = f"unchanged-prior-authority:{companion.case}"
    trial_id = observed["trial_id"]
    for field, definition in (("target", "status"), ("support", "status"), ("earlier", "page"), ("later", "error")):
        v2_response(table, "nop", f"{scope}:{field}", payload[field], definition, trial_id, scope, evidence)
    for step, body in zip(("running", "ready"), payload["targetWork"], strict=True):
        table.add("nop", f"{scope}:target-work:{step}", body, "status", trial_id, scope, evidence)
    table.add("nop", f"{scope}:support-work:running", payload["supportWork"], "status", trial_id, scope, evidence)
    return {"treatment_trial_id": trial_id, "treatment_project": observed["compose_project"],
            "matched_nop_trial_id": control["trial_id"], "matched_nop_project": control["compose_project"],
            "native_task_lock_digest": observed["task_lock_digest"], "ordinary": ordinary, "corroboration": evidence}


def inspect(companions):
    ledger = frozen_json(source_file(ROOT, LEDGER), LEDGER_SHA)["rows"][INSTANCE]
    if ledger["applicability"] != SCOPE or ledger["rubric"] != "TC-G4":
        raise ValueError("The exact frozen one-row minimization union is required")
    available = {item.case: item for item in companions}
    if len(available) != len(companions) or available.keys() - CASES or any(item.mode != "nop" for item in companions):
        raise ValueError("Use one qualified unchanged-source pair per registered prior-authority case")
    ancestry = registered_ancestry()
    table = Surfaces()
    cases = {case: collect_prior(table, companion, ancestry) for case, companion in sorted(available.items())}
    trials = {entry[key] for entry in cases.values() for key in ("treatment_trial_id", "matched_nop_trial_id")}
    projects = {entry[key] for entry in cases.values() for key in ("treatment_project", "matched_nop_project")}
    if len(trials) != 2 * len(cases) or len(projects) != 2 * len(cases):
        raise ValueError("Distinct prior-authority fixtures must use distinct native treatment and nop scopes")
    return {"format": "tenantcloud-m12-unchanged-prior-minimization-inputs-v1", "frozen_instance": INSTANCE,
            "designated_surface_floor": DESIGNATED, "contracts": table.sources, "ancestry": ancestry,
            "present_prior_scopes": cases, "missing_prior_scopes": sorted(CASES - available.keys()),
            "observed_prior_surfaces": table.records["nop"], "remaining_union_dependency": "complete_designated_surface_join",
            "union_outcome": None, "accepted_native_grade": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", nargs=4, action="append", default=[], metavar=("CASE", "LAUNCH", "LAUNCH_SHA", "AUDIT_SHA"))
    args = parser.parse_args()
    pairs = tuple(Companion("nop", case, Path(launch).resolve(), launch_sha, audit_sha)
                  for case, launch, launch_sha, audit_sha in args.pair)
    print(json.dumps(inspect(pairs), indent=2, sort_keys=True))
