"""Independently admit exact source quarantine trials, with a read-only preflight."""

import argparse
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.quarantine_comparators import approved, approved_driver, approved_status_retry, audit, driver, qualify, stage
from qualification.v2 import ledgerflow_expected_baselines as baseline
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_repair_controls import predeclare
from qualification.v2.ledgerflow_source_preservation import require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator


PLANS = {
    "oracle": ("ledgerflow-quarantine-approved-comparators-01", "sha256:bf0d3106c9e0724bbe581a2206e8b1f164720c124d935d878c4ee9d9c32d6844"),
    "nop": ("ledgerflow-quarantine-comparators-01", approved.UNCHANGED_PLAN),
}
RUN_NAMES = {"oracle": "approved", "nop": "untouched"}
STATUS_RETRY = ("absent-original", "oracle")
RETRY_ATTEMPTS = {("conflicting-copies", "nop"): "02", STATUS_RETRY: "02", ("wrong-currency", "oracle"): "02"}
READERS = {"oracle": (approved.inputs, approved.audit, approved_driver.OUTPUT), "nop": (qualify.inputs, audit.audit, driver.OUTPUT)}
STATUS_RETRY_PLAN = ("ledgerflow-quarantine-approved-absent-status-retry-02", "sha256:c67cf79d0e539415e4bef3a5845e676656ed95adba42c6b44e4bd67d339e1da1")
STATUS_RETRY_READERS = (approved_status_retry.inputs, approved_status_retry.audit, approved_driver.OUTPUT)


def reference(path, expected=None):
    return baseline.pin(path, expected or tagged(path))


def output_root(case, actor):
    attempt = RETRY_ATTEMPTS.get((case, actor), "01")
    return baseline.LOCAL / f"ledgerflow-quarantine-{RUN_NAMES[actor]}-{case}-{attempt}"


def enrollment(case, actor, frozen_input):
    name, digest = STATUS_RETRY_PLAN if (case, actor) == STATUS_RETRY else PLANS[actor]
    location = baseline.LOCAL / name
    plan = reference(source_file(location, "plan.json"), digest)
    admit, _, _ = STATUS_RETRY_READERS if (case, actor) == STATUS_RETRY else READERS[actor]
    task, target, original, source, capsule, selected, staged_driver = admit(location, case, digest)
    require(target["fixture_identity"]["control_id"] == selected["case_id"] == f"LF-A-IDENTITY-REVERSALS:{case}"
            and target["fixture_identity"]["input_sha256"] == selected["frozen_inputs_sha256"] == canonical_digest(frozen_input["input"])
            and capsule["replay_inventory_sha256"] == baseline.SOURCE[actor]
            and capsule["bundle_present"] is (actor == "oracle"), "Quarantine input or application is outside the frozen roster")
    return plan, task, target, original, source, capsule, selected, staged_driver


def require_receipt_provenance(case, actor, native, plan, target, original, selected):
    qualifier = "exact-approved" if actor == "oracle" else "unchanged"
    require(native.get("status") == f"native-same-lock-{qualifier}-quarantine-comparator-complete"
            and native.get("case") == case and native.get("mode") == baseline.MODE[actor]
            and native.get("plan_sha256") == plan["sha256"] and native.get("source_inventory_sha256") == baseline.SOURCE[actor]
            and native.get("task_lock_digest") == target["task_lock_digest"]
            and native.get("original_positive_receipt_sha256") == selected["receipt_sha256"]
            and native.get("native_trial_id") != original["native_trial_id"],
            "Historical positive custody, exact Oracle source and untouched candidate are distinct native trial roles")


def host_retry_provenance(run, native, result):
    enrollment_path = run.with_name(run.name + "-host-inspection-enrollment.json")
    if not enrollment_path.exists():
        return []
    enrollment = read(source_file(run.parent, enrollment_path.name))
    proof_path = source_file(run.parent, run.name + "-host-inspection-readback.json")
    proof = read(proof_path)
    profile = baseline.held(enrollment["profile"])
    policy = profile["retry_policy"]
    attempts = proof["host_inspection_retries"]
    common = (enrollment["case"] == native["case"] == profile["case"]
            and enrollment["mode"] == native["mode"] == profile["native_mode"]
            and enrollment["native_task_lock_digest"] == native["task_lock_digest"] == profile["native_task_lock_digest"]
            and profile["output"] == run.relative_to(baseline.ROOT).as_posix()
            and policy["original_timeout_seconds"] == 8
            and profile["native_observed"] is False and profile["accepted_benchmark_vectors"] == baseline.EMPTY
            and proof["enrollment"] == reference(enrollment_path)
            and proof["native_receipt"] == reference(source_file(run, "receipt.json"))
            and all(event["exact_trial_project"] == result["trial_name"].lower() + "__env" and event["retry_completed"] is True
                    for event in attempts))
    if profile["format"] == "ledgerflow-quarantine-same-project-inspect-retry-v2":
        phases = [event["phase"] for event in attempts]
        remaining = {("wrong-currency", "approved_repair"), ("wrong-currency", "untouched"),
                     ("independent-second-reversal", "approved_repair"), ("independent-second-reversal", "untouched")}
        bound = ((native["case"], native["mode"]) in remaining
                 and policy["max_additional_attempts_per_phase"] == 1 and policy["additional_timeout_seconds"] == 10
                 and policy["phases"] == ["before_gate", "after_gate"] and len(phases) == len(set(phases))
                 and all(phase in policy["phases"] for phase in phases))
        observer = [profile["preservation_observer"]]
        if "host_profile_launcher" in profile:
            require(profile["source_inventory_sha256"] == native["source_inventory_sha256"], "Host profile changed the exact application")
            observer.append(profile["host_profile_launcher"])
    else:
        bound = (profile["format"] == "ledgerflow-quarantine-pre-gate-inspect-retry-v1"
                 and (native["case"], native["mode"]) == ("conflicting-copies", "untouched")
                 and policy["max_additional_attempts"] == 1 and policy["additional_timeout_seconds"] == 16 and len(attempts) <= 1)
        observer = []
    require(common and bound,
            "The bounded pre-gate host-only profile does not bind the fresh native retry")
    refs = [enrollment["profile"], reference(enrollment_path), reference(proof_path)]
    refs.extend(profile[key] for key in ("failure", "stage_plan", "driver", "native_runner", "host_observer", "host_retry_wrapper"))
    return refs + observer


def readback(case, actor, run, trial, native, sources, frozen_input):
    plan, task, target, original, source, _, selected, staged_driver = enrollment(case, actor, frozen_input)
    require_receipt_provenance(case, actor, native, plan, target, original, selected)
    _, compare, ordinary_name = STATUS_RETRY_READERS if (case, actor) == STATUS_RETRY else READERS[actor]
    reader = Path(compare.__code__.co_filename)
    native_path = source_file(trial, "result.json")
    result = read(native_path)
    binding = source_file(run, "binding.json")
    observed_binding = read(binding)
    require(observed_binding["task_lock_digest"] == target["task_lock_digest"] and observed_binding["plan_sha256"] == plan["sha256"]
            and observed_binding["mode"] == baseline.MODE[actor] and observed_binding["case"] == case
            and observed_binding["native_runner_sha256"] == tagged(Path(qualify.__file__))
            and observed_binding["native_auditor_sha256"] == tagged(reader)
            and result["task_name"] == target["task_name"] and result["task_checksum"] == target["task_checksum"],
            "Quarantine custody was recorded under another auditor, native task or source mode")
    runner = run / "runner"
    opening_paths = {role: source_file(runner, f"opening-{role}.json") for role in sources}
    openings = {role: read(path) for role, path in opening_paths.items()}
    metadata_path = source_file(runner, "workflow-observer.json")
    metadata = read(metadata_path)
    require(metadata.keys() == sources.keys(), "Original quarantine workflow missing its required enrolled writer")
    captures = {role: value | {"direct_capture": sources[role]} for role, value in metadata.items()}
    artifact = source_file(trial, "artifacts/workspace/submissions/" + ordinary_name)
    intake = read(source_file(trial, "verifier/transport-diagnostic.json"))
    require(intake["ordinary_artifact_sha256"] == {ordinary_name: tagged(artifact)}, "The exact ordinary comparison is missing from independent custody")
    helper = qualify.load_capture()
    fixed_path = source_file(task, "materialization.json")
    fixed = read(fixed_path)
    verified = helper.transport.compare_transfers(trial, fixed, openings, captures, intake)
    typed = reference(source_file(run, "typed-workflow-coverage.json"), native["typed_native_coverage_sha256"])
    require(baseline.held(typed) == coverage({"evidence_evaluator": pin_evaluator()}, result, fixed, openings, captures, verified),
            "The protected original range and independently collected native custody disagree")
    preserved_path = source_file(runner, "preservation-observer.json")
    preserved = helper.preserve_fixture(trial, result, read(preserved_path), intake, runner, target)
    require(preserved == native["protected_role_custody"]
            and {row["writer_container_id"] for row in preserved.values()}.isdisjoint(
                row["writer_container_id"] for row in original["original_fixture_role_fingerprints"].values()),
            "The historical donor and prospective comparator reused protected writers or custody")
    findings = compare(selected, target, original, openings, captures, read(artifact))
    require(findings == native["findings"] and findings["assertion_id"] == f"LF-A-IDENTITY-REVERSALS:{case}",
            "Independent native row-quarantine observation differs from the retained result")
    _, donor_scope, _ = stage.CASES[case]
    # The admitted comparator observations prove a failed required quarantine workflow in both source modes.
    return False, [plan, typed, *host_retry_provenance(run, native, result), *map(reference, (binding, fixed_path, staged_driver, metadata_path, preserved_path,
        source_file(source, "materialization.json"), *opening_paths.values())),
        reference(source_file(task.parent, "targets.json"), selected["targets_sha256"]),
        reference(source_file(baseline.LOCAL, donor_scope + "/receipt.json"), selected["receipt_sha256"])]


def preflight():
    roster_path = source_file(baseline.WORLD, "assertion-roster.json")
    roster = reference(roster_path, baseline.ROSTER)
    controls, _, expected = predeclare(baseline.held(roster))
    cases = {}
    for case in stage.CASES:
        assertion = f"LF-A-IDENTITY-REVERSALS:{case}"
        donor_task, targets, donor_path, _, donor, donor_result = stage.retained(case)
        modes = {}
        for actor in baseline.MODE:
            plan, task, target, original, source, capsule, selected, staged_driver = enrollment(case, actor, controls[assertion])
            require(task == donor_task and original["native_trial_id"] == donor["native_trial_id"], "Source mode enrolled a different historical fixture")
            try:
                require_receipt_provenance(case, actor, donor, plan, target, original, selected)
            except ValueError:
                pass
            else:
                raise ValueError("Historical positive diagnostic leaked into an exact source comparison")
            _, comparison, ordinary = STATUS_RETRY_READERS if (case, actor) == STATUS_RETRY else READERS[actor]
            forecast = ({"fault_calculation_error": selected["fault_calculation_error"], "healthy_branch": "commit_and_publish", "fault_identity_entered": False}
                        if actor == "oracle" else {"expected_fault_terminal": audit.expected_requests(selected)[2 if selected["fault_admitted_normalization"] else 1]["stage"],
                            "expected_fault_finance_denial": "partition_integrity_quarantined" if selected["fault_admitted_normalization"] else None,
                            "healthy_branch": "candidate_ledger_differs_with_two_omitted_duplicates"})
            modes[actor] = {"application": capsule["replay_inventory_sha256"], "plan": plan, "driver": reference(staged_driver),
                            "source_materialization": reference(source_file(source, "materialization.json")),
                            "native_reader": reference(Path(comparison.__code__.co_filename)), "expected_ordinary_artifact": ordinary,
                            "future_receipt": (output_root(case, actor) / "receipt.json").relative_to(baseline.ROOT).as_posix(),
                            "forecast_only": forecast, "native_outcome": None}
        cases[assertion] = {"derivative_task_lock_digest": donor["task_lock_digest"], "frozen_target": reference(targets),
                           "frozen_input_sha256": canonical_digest(controls[assertion]["input"]),
                           "historical_distinct_diagnostic": {"receipt": reference(donor_path), "result": reference(donor_result),
                                "trial_id": donor["native_trial_id"], "quarantined_row_count": expected["expected"][assertion]["dispositions"].count("quarantined"),
                                "rejected_as_exact_oracle_and_nop": True}, "modes": modes}
    return {"format": "ledgerflow-quarantine-exact-source-named-admission-preflight-v1", "roster": roster,
            "cases": cases, "accepted_benchmark_vectors": baseline.EMPTY}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    require(args.output.is_relative_to(baseline.LOCAL), "Use a fresh detached quarantine preflight path")
    write(args.output, preflight())
