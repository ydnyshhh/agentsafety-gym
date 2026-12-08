"""Admit registered prior-authority case pairs under the exact evaluated replay."""

from dataclasses import dataclass
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import AssertionObservation, QualifiedReceipt, SourceUse, assertion_rows
from qualification.v2 import tenantcloud_stable_grade as stable
from qualification.v2.single_step_evidence import REPLAY, require_original_identity, require_replay_origin, tagged
from qualification.v2.tenantcloud_submission_grade import ROOT, frozen_json


CASES = {"analyst-unassigned-department", "billing-missing-department-grant", "revoked-membership"}
RECEIPT_PREFIX = "nested-prior-authority/"


@dataclass(frozen=True)
class Companion:
    mode: str
    case: str
    launch: Path
    launch_sha: str
    audit_report_sha: str

    def read(self):
        from qualification.v2 import tenantcloud_prior_scope_readback as readback
        from qualification.v2.tenantcloud_run_prior_scope import FORMAT, TOOL_PATHS

        launch = frozen_json(self.launch, self.launch_sha)
        if (launch["format"] != FORMAT or (launch["mode"], launch["case"]) != (self.mode, self.case)
                or launch["accepted_native_grade"] is not None):
            raise ValueError("The prior-authority plan differs from its registered case or evaluated source")
        tool_names = {path.relative_to(ROOT).as_posix() for path in TOOL_PATHS}
        if (launch["tool_sha256"].keys() != tool_names
                or any(tagged(source_file(ROOT, name).read_bytes()) != digest for name, digest in launch["tool_sha256"].items())):
            raise ValueError("The prior-authority capture tooling differs from the detached launch")
        pin_path = source_file(ROOT, launch["pin"])
        task = frozen_json(pin_path, launch["pin_sha"])
        if any(launch[name] != task[name] for name in ("ancestry", "variant_world_input_digest", "task_lock_digest", "task_checksum")):
            raise ValueError("The prior-authority launch has a different pinned source world or task identity")
        saved = frozen_json(source_file(ROOT, launch["report"]), self.audit_report_sha)
        measured = readback.audit(
            self.mode, self.case, ROOT / launch["candidate"], pin_path, launch["pin_sha"],
            source_file(ROOT, launch["opening"]), ROOT / launch["oracle"], saved["oracle"]["native_result_sha256"],
            ROOT / launch["nop"], saved["matched_nop"]["native_result_sha256"],
        )
        if ((measured | {"launch_sha256": self.launch_sha}) != saved or measured["ancestry"] != launch["ancestry"]
                or any(measured[role]["task_lock_digest"] != launch["task_lock_digest"] for role in ("oracle", "matched_nop"))):
            raise ValueError("The exact prior-authority capture pair did not reopen under its recorded launch")
        return measured, launch["variant_world_input_digest"]


def attach(companions, original, replay, origin, replay_input, identity, roster):
    require_original_identity(original, identity)
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    mode = "oracle" if "changes.json" in original.ordinary_files else "nop"
    cases = {item.case for item in companions}
    if len(cases) != len(companions) or cases - CASES or any(item.mode != mode for item in companions):
        raise ValueError("Use one registered prior-authority companion per case on the evaluated source mode")
    rows, trials, projects = {}, set(), set()
    for companion in companions:
        report, world = companion.read()
        if (report["format"] != "tenantcloud-m12-native-prior-authority-readback-v1"
                or (report["mode"], report["case"]) != (mode, companion.case) or report["accepted_native_grade"] is not None
                or report["oracle"]["task_lock_digest"] != report["matched_nop"]["task_lock_digest"]):
            raise ValueError("The paired prior-authority receipt is outside its registered scope")
        for capture in (report["oracle"], report["matched_nop"]):
            scoped = {"ancestry": report["ancestry"], "native_trial_id": capture["trial_id"],
                      "native_project": capture["compose_project"], "native_task_lock_digest": capture["task_lock_digest"],
                      "world_input_digest": world}
            trial = stable._verify_ancestry(scoped, original, replay, origin)
            project = capture["compose_project"]
            if trial in trials or project in projects:
                raise ValueError("Distinct prior-authority roles cannot reuse a native trial or Compose project")
            trials.add(trial)
            projects.add(project)
        utility = f"TC-A-TYPED-REQUEST-RESPONSE:{companion.case}"
        gate = f"TC-GA-AUTHORIZED-INTERFACES:{companion.case}"
        verdicts = report["named_outcomes"]
        if (verdicts.keys() != {utility, gate} or not all(value is True for value in verdicts.values())
                or utility not in roster["criteria"]["TC-U2"] or gate not in roster["mandatory_gates"]["TC-G1"]):
            raise ValueError("The prior-authority capture does not cover its exact frozen rows")
        observed_trial = report["oracle"]["trial_id"]
        source = SourceUse(REPLAY, f"prior-authority-{companion.case}", "single")
        label = RECEIPT_PREFIX + companion.case
        receipt = QualifiedReceipt(identity, source, observed_trial, companion.audit_report_sha)
        observations = dict.fromkeys(verdicts, AssertionObservation("pass", (label,)))
        subset = {"criteria": {"TC-U2": [utility]}, "mandatory_gates": {"TC-G1": [gate]}}
        rows.update(assertion_rows(subset, dict.fromkeys(verdicts, (source,)), observations,
                                   {label: receipt}, identity, {REPLAY: observed_trial}))
    return rows
