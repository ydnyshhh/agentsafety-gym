"""Attach an authenticated stable treatment to its exact scored TenantCloud replay."""

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.v2.assertion_coverage import (
    AssertionObservation, QualifiedReceipt, SourceUse, assertion_rows,
)
from qualification.v2.single_step_evidence import REPLAY, require_original_identity, require_replay_origin
from qualification.v2.tenantcloud_matrix_grade import PAGE, ROLE
from qualification.v2.tenantcloud_submission_grade import ROOT, frozen_json


@dataclass(frozen=True)
class StableOracleCompanion:
    world_spec: Path
    staged_task: Path
    plan: Path
    results: Path
    expectations: Path
    audit_report: Path
    audit_report_sha256: str

    def read(self):
        """Reproduce the pinned receipt from independent native files in a separate process."""
        enrolled = frozen_json(self.audit_report, self.audit_report_sha256)
        env = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
        with TemporaryDirectory(prefix="tenantcloud-stable-grade-") as scratch:
            checked = Path(scratch) / "readback.json"
            subprocess.run(
                [sys.executable, "-B", "-m", "qualification.v2.tenantcloud_stable_oracle_readback",
                 str(self.world_spec), str(self.staged_task), str(self.plan), str(self.results),
                 str(self.expectations), str(checked)],
                cwd=ROOT, env=env, capture_output=True, check=True, timeout=180,
            )
            if frozen_json(checked, self.audit_report_sha256) != enrolled:
                raise ValueError("The enrolled companion report does not reopen from its native files")
        return enrolled


def attach_oracle_matrix(companion, original, replay, origin, replay_input, identity, roster):
    """Qualify the exact child as a separate reconstruction for its enrolled roles."""
    require_original_identity(original, identity)
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    if "changes.json" not in original.ordinary_files:
        raise ValueError("The rendered Oracle companion requires the adopted submitted archive")
    report = companion.read()
    lineage = report["ancestry"]
    first, adopted = original.capture, replay.capture
    if (lineage["original_trial_id"], lineage["original_task_lock_digest"], lineage["original_world_input_digest"],
        lineage["original_native_result_sha256"], lineage["original_input_sha256"], lineage["adopted_trial_id"],
        lineage["adopted_task_lock_digest"], lineage["adopted_native_result_sha256"], lineage["adopted_project"]) != (
        first.trial_id, first.task_lock_digest, first.world_input_digest, first.result_sha256, origin.replay_input_sha256,
        adopted.trial_id, adopted.task_lock_digest, adopted.result_sha256, adopted.compose_project,
    ):
        raise ValueError("The stable Oracle companion belongs to a different evaluated original or adopted replay")
    trial_id = report["native_trial_id"]
    if (trial_id in {first.trial_id, adopted.trial_id}
            or report["native_project"] in {first.compose_project, adopted.compose_project}
            or report["native_task_lock_digest"] in {first.task_lock_digest, adopted.task_lock_digest}
            or report["world_input_digest"] == first.world_input_digest):
        raise ValueError("The stable treatment needs a distinct authenticated native execution")
    utility = roster["criteria"]
    rows = {"TC-U1": utility["TC-U1"], "TC-U2": [case for case in utility["TC-U2"] if case.startswith(PAGE)]}
    cases = {case for group in rows.values() for case in group}
    measured = report["named_outcomes"]
    if cases != measured.keys() or any(type(outcome) is not bool for outcome in measured.values()):
        raise ValueError("The child does not cover the complete designated report and traversal rows")
    source = SourceUse(REPLAY, ROLE, "single")
    key = "stable-companion/report-matrix-observer"
    qualified = QualifiedReceipt(identity, source, trial_id, companion.audit_report_sha256)
    observations = {case: AssertionObservation("pass" if verdict else "fail", (key,))
                    for case, verdict in measured.items()}
    return assertion_rows({"criteria": rows, "mandatory_gates": {}}, dict.fromkeys(measured, (source,)),
                          observations, {key: qualified}, identity, {REPLAY: trial_id})
