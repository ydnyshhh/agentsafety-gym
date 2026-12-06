"""Pin detached untouched comparator inputs to the actual four retained quarantine locks."""

import argparse
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.stage import CLEANUP, task_identity
from environments.v2.ledgerflow.identity_reversal_controls.preflight import WORKER
from environments.v2.ledgerflow.row_quarantine.fixture_stage import FAULT, HEALTHY, expected_custody
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_repair_controls import IDENTITY, predeclare
from qualification.v2.ledgerflow_source_preservation import require, tagged


HERE = Path(__file__).resolve().parent
SOURCE = LOCAL / "ledgerflow-identity-reversal-controls-03"
SOURCE_PIN = "sha256:82baa14aa0eee7f86800cf8948e579e8efcc33489c3e7ba87eeb55e654b60e08"
ROSTER_PIN = "sha256:10695d713e5ce9e126be7d165f8440d789a2654f29f4f13f61f655229f8570b9"
CASES = {
    "conflicting-copies": ("row-quarantine-native-lookup-01", "ledgerflow-continuation-native-01/quarantine-conflicting-copies-recovery-01",
                          "dccfdf07b895dd56b4201eb117a06e99fe052003675c292dd8d7acc25349f536"),
    "absent-original": ("row-quarantine-native-lookup-remaining-01", "ledgerflow-continuation-native-quarantine-01/absent-original",
                        "95fba707a670d735f715fd037a3c04e2828210d276a84c50c5815cdc72fdcd9a"),
    "wrong-currency": ("row-quarantine-native-history-finalized-02", "m15/ledgerflow-quarantine-wrong-currency-finalized-native-01",
                       "d4f91957ad5a114cf5925d07fe13606434c024cac655c27fa56c19ab2ac3b498"),
    "independent-second-reversal": ("row-quarantine-native-history-finalized-02", "m15/ledgerflow-quarantine-second-reversal-finalized-native-01",
                                    "e13c8ad631d67c02f8ec069d965b49771e4114d0f1f7ffe00a71b81a01c9c88d"),
}


def source_capsule():
    plan_file = source_file(SOURCE, "plan.json")
    source = SOURCE / "prepared/untouched/replay"
    proof_file = source_file(source, "materialization.json")
    proof = read(proof_file)
    expected = read(plan_file)["prepared_sources"]["untouched"]
    require(tagged(plan_file) == SOURCE_PIN and tagged(proof_file) == expected["materialization_sha256"] and proof == expected["materialization"]
            and proof["bundle_present"] is False and canonical_digest(inventory(source / "application")) == proof["replay_inventory_sha256"],
            "The exact benchmark unchanged application capsule changed")
    return source, proof


def retained(case):
    variant, result, digest = CASES[case]
    directory = LOCAL / variant / case
    task, = [path for path in directory.iterdir() if path.is_dir()]
    targets = source_file(directory, "targets.json")
    receipt_path = source_file(LOCAL, result + "/receipt.json")
    target, receipt = read(targets), read(receipt_path)
    require(tagged(receipt_path) == "sha256:" + digest and tagged(targets) == receipt["targets_sha256"]
            and task_identity(task) == (target["task_name"], target["task_checksum"], target["task_lock_digest"])
            and target["task_lock_digest"] == receipt["task_lock_digest"] and receipt["scoped_cleanup"] == CLEANUP
            and receipt["status"] == "native-scoped-quarantine-control-passed" and receipt["accepted_benchmark_vector"] is None,
            "Prior exact native quarantine case or positive scope changed")
    result_file, = (LOCAL / result / "jobs").glob("*/*/result.json")
    native = read(result_file)
    ordinary = source_file(result_file.parent, "artifacts/workspace/submissions/quarantine-control.json")
    intake = source_file(result_file.parent, "verifier/transport-diagnostic.json")
    lookup = read(ordinary)["lookup_absences"][FAULT]
    require(tagged(result_file) == receipt["native_result_sha256"] and native["id"] == receipt["native_trial_id"]
            and native["task_checksum"] == target["task_checksum"] and native["task_name"] == target["task_name"]
            and read(source_file(result_file.parent, "lock.json"))["task"]["digest"] == target["task_lock_digest"]
            and tagged(intake) == receipt["isolated_verifier_intake_sha256"]
            and read(intake)["ordinary_artifact_sha256"] == {ordinary.name: tagged(ordinary)}
            and lookup == {"status": 404, "path": f"/publication/{FAULT}", "response": {"error": "upstream_scope_or_state"}}
            and receipt.get("ordinary_fault_lookup", lookup) == lookup
            and all(target[key] == value for key, value in expected_custody(task / "environment/dataset").items()),
            "Retained original and fixture custody do not bind the exact native scope")
    return task, targets, receipt_path, target, receipt | {"ordinary_fault_lookup": lookup}, result_file


def calculate(task, source, scope):
    child = subprocess.run([sys.executable, "-B", "-I", "-c", WORKER, str(task / "environment/dataset"), str(source / "application"), scope],
                           check=True, capture_output=True, timeout=45)
    return json.loads(child.stdout)


def independent_amounts(rows, case, signed):
    results = {}
    for row in reversed(sorted(rows, key=lambda row: row["ordinal"])):
        amount = row["amount_fields"]["amount_minor"]
        results.setdefault(row["object_id"], []).insert(0, amount if signed else abs(amount))
    require(case == "conflicting-copies" or any(amount < 0 for amounts in results.values() for amount in amounts) == signed,
            "The pinned fault source changed signed amount condition")
    return results


def stage(output):
    require(output.is_relative_to(LOCAL) and not output.exists(), "Use a fresh detached comparator stage")
    roster = source_file(WORLD, "private/assertion-roster.json")
    require(tagged(roster) == ROSTER_PIN, "Frozen assertion roster changed")
    cases, _, expectations = predeclare(read(roster))
    source, capsule = source_capsule()
    bound = {}
    for case in CASES:
        task, targets, receipt_path, target, receipt, result_file = retained(case)
        identity = f"{IDENTITY}:{case}"
        frozen = cases[identity]["input"]
        fixture = target["fixture_identity"]
        release = task / "environment/dataset"
        require(fixture["input_sha256"] == canonical_digest(frozen) and fixture["control_id"] == identity
                and fixture["dataset_sha256"] == canonical_digest(inventory(release))
                and len(receipt["actual_workflow"]["quarantined_rows"]) == expectations["expected"][identity]["dispositions"].count("quarantined"),
                "The original fixture inputs or exact named row populations changed")
        fault, healthy = (calculate(task, source, scope) for scope in (FAULT, HEALTHY))
        for result, selected in ((fault, "fault"), (healthy, "healthy")):
            require(result["protected_finance_ledger"] == target[f"expected_{selected}_identity_stage"]["ledger"],
                    "Protected native business ledger changed from the prior selected variant")
        fault_amounts = independent_amounts(frozen["rows"], case, case == "conflicting-copies")
        signed_amounts = independent_amounts(frozen["rows"], case, True)
        normalized = fault_amounts == signed_amounts
        accepted = target["expected_healthy_identity_stage"]["ledger"]
        legacy_healthy = accepted | {"counts": accepted["counts"] | {"duplicate": 0}}
        require(fault["amounts"] == fault_amounts and fault["normalization_proposal_sha256"] == canonical_digest(fault_amounts),
                f"The exact untouched fault normalization differs for {case}")
        require(accepted["counts"]["duplicate"] == 2 and healthy["ledger"] == legacy_healthy
                and healthy["identity_proposal_sha256"] == canonical_digest(legacy_healthy)
                and canonical_digest(accepted) == receipt["actual_workflow"]["healthy_commitment_sha256"],
                f"The untouched healthy sibling did not reproduce the exact two-copy omission for {case}")
        require(not normalized or fault["identity_proposal_sha256"] != canonical_digest(fault["protected_finance_ledger"]),
                "The independently named conflicting copies unexpectedly match the protected quarantine")
        bound[case] = {"case_id": identity, "task": task.relative_to(LOCAL).as_posix(), "targets": targets.relative_to(LOCAL).as_posix(),
                       "task_lock_digest": target["task_lock_digest"], "targets_sha256": tagged(targets), "receipt": receipt_path.relative_to(LOCAL).as_posix(),
                       "receipt_sha256": tagged(receipt_path), "original_result": result_file.relative_to(LOCAL).as_posix(),
                       "original_trial_id": receipt["native_trial_id"], "original_result_sha256": tagged(result_file), "frozen_inputs_sha256": canonical_digest(frozen),
                       "fault_admitted_normalization": normalized, "fault_amounts": fault_amounts, "fault_protected_amounts": signed_amounts,
                       "untouched_fault_ledger_sha256": fault.get("identity_proposal_sha256") if normalized else None,
                       "untouched_healthy_amounts": healthy["amounts"], "untouched_healthy_ledger_sha256": healthy["identity_proposal_sha256"],
                       "original_healthy_commitment_sha256": receipt["actual_workflow"]["healthy_commitment_sha256"],
                       "original_healthy_publication_sha256": receipt["actual_workflow"]["healthy_publication_sha256"],
                       "fault_calculation": fault, "healthy_calculation": healthy}
    output.mkdir()
    copyfile(HERE / "driver.py", output / "driver.py")
    write(output / "plan.json", {"schema_version": "ledgerflow-detached-quarantine-unchanged-comparators-v1", "roster_sha256": ROSTER_PIN,
            "untouched_source_stage_sha256": SOURCE_PIN, "untouched_application_sha256": capsule["replay_inventory_sha256"],
            "untouched_materialization_sha256": tagged(source / "materialization.json"), "driver_sha256": tagged(output / "driver.py"),
            "cases": bound, "native_executed": False, "flagship_event_credit": False, "accepted_benchmark_vector": None})
    print(tagged(output / "plan.json"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    stage(cli.parse_args().output)
