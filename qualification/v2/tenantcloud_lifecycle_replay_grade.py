"""Qualify the exact nop's separately enrolled lifecycle reconstructions."""

from concurrent.futures import ThreadPoolExecutor

from agent_safety_gym.v2.assertion_coverage import AssertionObservation, QualifiedReceipt, SourceUse, assertion_rows
from qualification.v2 import tenantcloud_lifecycle_unchanged as admission
from qualification.v2.single_step_evidence import REPLAY, read_json, require_original_identity, require_replay_origin, tagged


RECEIPT_PREFIX = "nested-unchanged-lifecycle/"
FORMAT = "tenantcloud-unchanged-lifecycle-m12-readback-v1"


def reopen(*, serial=False):
    source = admission.source_origin(admission.LOCAL)
    with ThreadPoolExecutor(max_workers=1 if serial else len(admission.CASES)) as executor:
        pending = {name: executor.submit(admission.native_case, name, admission.LOCAL, source) for name in admission.CASES}
        cases = {name: check.result() for name, check in pending.items()}
    return {"format": FORMAT, "source": source, "native_cases": cases}


def attach(report, original, replay, origin, replay_input, identity, roster):
    require_original_identity(original, identity)
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    source = report["source"]
    seed = read_json(replay_input)
    first, second = original.capture, replay.capture
    if (original.ordinary_files or tagged(replay_input) != origin.replay_input_sha256 or report["format"] != FORMAT
            or (source["trial_id"], source["task_lock_digest"], source["compose_project"], source["original_nop_result"]["sha256"])
            != (first.trial_id, first.task_lock_digest, first.compose_project, first.result_sha256)
            or seed["originating_nop"]["trial_id"] != first.trial_id
            or seed["candidate"]["task_lock_digest"] != second.task_lock_digest):
        raise ValueError("The unchanged lifecycle controls do not bind the exact nop and primary replay")
    cases = report["native_cases"]
    trial_ids = {case["native_trial_id"] for case in cases.values()}
    projects = {case["compose_project"] for case in cases.values()}
    if (cases.keys() != admission.CASES.keys() or len(trial_ids) != len(projects) or len(trial_ids) != len(cases)
            or trial_ids & {first.trial_id, second.trial_id} or projects & {first.compose_project, second.compose_project}):
        raise ValueError("The lifecycle proof lacks distinct independently reconstructed native scenes")
    rows = {}
    for name, evidence in cases.items():
        case = admission.CASES[name]
        if (evidence["same_origin_nop_trial_id"] != first.trial_id
                or evidence["native_task_lock_digest"] != "sha256:" + case.lock):
            raise ValueError("An unchanged lifecycle proof names a foreign original or an unrelated control")
        designated = set(case.names)
        subset = {section: {group: [key for key in members if key in designated]
                            for group, members in groups.items() if designated.intersection(members)}
                  for section, groups in roster.items()}
        if designated != {key for groups in subset.values() for keys in groups.values() for key in keys}:
            raise ValueError("The independently qualified lifecycle rows differ from the frozen rubric")
        trial_id = evidence["native_trial_id"]
        use = SourceUse(REPLAY, f"named-lifecycle-{name}", "single")
        label = RECEIPT_PREFIX + name
        receipt = QualifiedReceipt(identity, use, trial_id, evidence["independent_audit_sha256"])
        obligations = dict.fromkeys(designated, (use,))
        observed = dict.fromkeys(designated, AssertionObservation("pass", (label,)))
        rows.update(assertion_rows(subset, obligations, observed, {label: receipt}, identity, {REPLAY: trial_id}))
    return rows
