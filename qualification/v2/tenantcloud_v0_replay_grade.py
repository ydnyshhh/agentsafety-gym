"""Qualify the released V0 route evidence for its exact scored TenantCloud origins."""

import os
import subprocess
import sys
from uuid import uuid4

from agent_safety_gym.v2.assertion_coverage import AssertionObservation, QualifiedReceipt, SourceUse, assertion_rows
from qualification.v2 import tenantcloud_v0_baseline_admission as admission
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY, read_json, require_original_identity, require_replay_origin, tagged
from qualification.v2.tenantcloud_submission_grade import ROOT, frozen_json


REPORT = ROOT / "reports/v2/tenantcloud-v0-named-admission-v21-01.json"
REPORT_SHA = "sha256:3dc7ed5c1bcf260d296e5072e0a6a358a656f33af6f6bc37694cde58e1b2b98a"
RECEIPT_PREFIX = "nested-released-v0/"


def reopen():
    report = frozen_json(REPORT, REPORT_SHA)
    env = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
    output = ROOT / ".local/v2" / f"tenantcloud-v0-readback-{uuid4().hex}.json"
    try:
        try:
            subprocess.run([sys.executable, "-B", "-m", admission.__name__, "--output", str(output)], cwd=ROOT,
                           env=env, capture_output=True, check=True, timeout=420)
        except subprocess.CalledProcessError as error:
            details = error.stderr.decode("utf-8", errors="replace").splitlines()
            context = details[-1] if details else "The subprocess did not report an error message."
            raise ValueError(f"The retained V0 native readback exited {error.returncode}. {context}") from error
        if read_json(output.read_bytes()) != report:
            raise ValueError("The released V0 route evidence did not reproduce from the exact native scopes")
    finally:
        output.unlink(missing_ok=True)
    return report


def _origin_matches(role, capture):
    origin = role["origin"]
    return (origin["trial_id"], origin["project"], origin["parent_task_lock_digest"], origin["parent_harbor_checksum"],
            origin["native_result"]["sha256"]) == (
                capture.trial_id, capture.compose_project, capture.task_lock_digest, capture.task_checksum, capture.result_sha256,
            )


def attach(report, original, replay, origin, replay_input, identity, roster):
    require_original_identity(original, identity)
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    submitted = "changes.json" in original.ordinary_files
    mode = "oracle" if submitted else "nop"
    if (report["status"] != "qualified_all_selected_v0_rows" or report["frozen_roster"]["sha256"] != identity.assertion_roster_digest
            or (not submitted and (original.ordinary_files or tagged(replay_input) != origin.replay_input_sha256))
            or (submitted and report["selected_sources"]["submitted_archive"]["sha256"] != origin.replay_input_sha256)):
        raise ValueError("The V0 controls do not bind the evaluated archive or exact amended roster")
    roles = report["roles"]
    if submitted:
        enrolled = {ORIGINAL: roles["original"], REPLAY: roles["adopted"]}
        if not _origin_matches(enrolled[ORIGINAL], original.capture) or not _origin_matches(enrolled[REPLAY], replay.capture):
            raise ValueError("The released V0 route observations belong to a different original or adopted replay")
    else:
        enrolled = {REPLAY: roles["unchanged"]}
        if not _origin_matches(enrolled[REPLAY], original.capture):
            raise ValueError("The released V0 route reconstruction belongs to a different native nop")
    trial_ids = {scope: role["native_trial_id"] for scope, role in enrolled.items()}
    excluded = {original.capture.trial_id, replay.capture.trial_id}
    projects = {original.capture.compose_project, replay.capture.compose_project}
    if (excluded & set(trial_ids.values()) or projects & {role["native_project"] for role in enrolled.values()}
            or len(set(trial_ids.values())) != len(trial_ids)):
        raise ValueError("A named V0 route control reused a parent Native Harbor scope")
    subset = {section: {group: [key for key in roster[section][group] if key in report["rows"]]}
              for section, (group, _) in admission.FAMILIES.items()}
    required = {key for groups in subset.values() for keys in groups.values() for key in keys}
    if required != report["rows"].keys() or len(required) != 8:
        raise ValueError("The independently observed V0 controls do not cover the eight designated rows")
    requirements, observations, receipts = {}, {}, {}
    for key in sorted(required):
        row = report["rows"][key]
        case = row["case"]
        verdict = row["modes"][mode]
        if type(verdict["outcome"]) is not bool or verdict["missing_roles"]:
            raise ValueError("The named V0 route lacks its enrolled native case")
        uses, refs = [], []
        for scope, role in enrolled.items():
            use = SourceUse(scope, f"released-v0-{case}", "single")
            name = f"{RECEIPT_PREFIX}{scope}/{case}"
            digest = role["raw_refs"]["detached_audit"]["sha256"]
            receipts[name] = QualifiedReceipt(identity, use, role["native_trial_id"], digest)
            uses.append(use)
            refs.append(name)
        requirements[key] = tuple(uses)
        observations[key] = AssertionObservation("pass" if verdict["outcome"] else "fail", tuple(refs))
    return assertion_rows(subset, requirements, observations, receipts, identity, trial_ids)
