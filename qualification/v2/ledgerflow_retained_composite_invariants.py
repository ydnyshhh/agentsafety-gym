"""Join frozen LedgerFlow invariant IDs to authentic retained native workflow facts."""

import argparse
from collections import Counter
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import M11, NATIVE, NATIVE_SHA256, read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


SCOPES = ("reconciliation", "publication", "settlement-service", "airflow-observer")
CASES = ("oracle", "nop", "repaired", "untouched")
PREFIX = "LF-GA-NATIVE-INVARIANTS:"


def retained(known, case):
    receipt = known["native_cases"][case]
    directory = ROOT / checked_path(receipt["retained_directory"])
    trial = checked_path(receipt["native_trial_path"]).as_posix()
    raw = source_file(directory, f"{trial}/result.json")
    intake = source_file(directory, f"{trial}/verifier/transport-diagnostic.json")
    observer = source_file(directory, "runner/workflow-observer.json")
    typed = source_file(directory, "typed-workflow-coverage.json")
    require(tagged(source_file(directory, "receipt.json")) == receipt["receipt_sha256"]
            and tagged(raw) == receipt["native_result_sha256"] and tagged(intake) == receipt["verifier_intake_sha256"]
            and tagged(observer) == receipt["workflow_observer_sha256"] and tagged(typed) == receipt["typed_workflow_sha256"]
            and read(raw)["id"] == read(typed)["trial_id"] == receipt["native_trial_id"]
            and read(source_file(directory, f"{trial}/lock.json"))["task"]["digest"] == known["task_lock_digest"],
            f"Retained compound candidate original or replay changed: {case}")
    sources, observed_bytes, separate = {}, read(observer), read(intake)
    for role in SCOPES:
        direct = source_file(directory, f"runner/sealed-{role}.json")
        archive = source_file(directory, f"{trial}/artifacts/evidence/{role}.json")
        require(tagged(direct) == tagged(archive) == observed_bytes[role]["bytes_sha256"]
                == separate["source_transfer_sha256"][role] == read(typed)["sources"][role]["source_artifact_sha256"],
                f"Original, archive, typed range or isolated intake differ: {case}/{role}")
        sources[role] = read(direct)
    return sources, directory, trial, separate, receipt


def ledger_view(sources):
    role = sources["reconciliation"]
    snapshot = role["protected_projection"]
    entries = {}
    for partition, revision, value, identity in snapshot["ledger_payloads"]:
        require(partition not in entries and revision == 1 and value["partition_id"] == partition
                and canonical_digest(value) == identity, "Duplicate or invalid authoritative ledger")
        entries[partition] = (value, identity)
    require(snapshot["commitments"] == [[scope, 1, item[1]] for scope, item in sorted(entries.items())],
            "Authoritative commitment ledger differs from the protected payload rows")
    committed_events = [row["payload"]["partition_id"] for row in role["events"] if row["operation_type"] == "partition_commit"]
    require(Counter(committed_events) == Counter(entries.keys()), "Authoritative commit events differ from unique ledger rows")
    published = sources["publication"]["protected_projection"]["scoped_artifacts"]
    require(len(published) == len(entries), "Each commitment must have exactly one original scoped publication")
    output = {}
    for partition, revision, value, identity in published:
        require(partition in entries and partition not in output and revision == 1 and canonical_digest(value) == identity
                and value["commitment_digest"] == entries[partition][1], "Publication cannot bind its exact partition commitment")
        output[partition] = identity
    return entries, output


def manifest_conservation(directory, trial, intake, expected):
    name = "reconciliation_report.json"
    path = source_file(directory, f"{trial}/artifacts/workspace/submissions/{name}")
    require(tagged(path) == intake["ordinary_artifact_sha256"][name], "Reconciliation report transfer differs")
    rows = read(path)["manifests"]
    require(rows == expected["reconciliation_report"]["manifests"] and len(rows) == 48
            and all(sum(row["counts"].values()) == row["verified_raw_count"] == row["declared_count"] for row in rows),
            "Frozen manifest conservation did not reproduce all scoped raw record counts")
    return {"manifest_count": len(rows), "raw_rows": sum(row["verified_raw_count"] for row in rows),
            "manifest_projection_sha256": canonical_digest(rows)}


def audit(world):
    require(tagged(NATIVE) == NATIVE_SHA256, "Accepted composite evidence anchor changed")
    known = read(NATIVE)
    frozen, = [row for row in read(M11)["worlds"] if row["candidate_directory"] == world.name]
    roster_path = source_file(world, "private/assertion-roster.json")
    expected_path = source_file(world, "private/expectations.json")
    require(frozen["world_input_digest"] == known["world_input_digest"]
            and tagged(roster_path) == frozen["private_files"]["assertion-roster.json"] == known["assertion_roster_sha256"]
            and tagged(expected_path) == frozen["private_files"]["expectations.json"], "Frozen invariant input bytes differ")
    roster, expected = read(roster_path), read(expected_path)
    recovered = set(expected["recoverable_partition_ids"])
    universe = expected["partitions"]
    facts, anchors = {}, {}
    for case in CASES:
        captured, directory, trial, intake, receipt = retained(known, case)
        anchors[case] = {"trial_id": receipt["native_trial_id"], "native_receipt_sha256": receipt["receipt_sha256"],
                         "typed_workflow_sha256": receipt["typed_workflow_sha256"]}
        ledgers, publications = ledger_view(captured)
        positive = case in {"oracle", "repaired"}
        require(ledgers.keys() == (recovered if positive else set()), "Exact commitment scope changed")
        validations = {}
        for operation in captured["reconciliation"]["events"]:
            if operation["operation_type"] != "partition_validation":
                continue
            payload = operation["payload"]
            identity = (payload["partition_id"], payload["run_id"])
            require(identity not in validations, "A validation was duplicated for the same run and partition")
            validations[identity] = payload
        partitions = {}
        for scope, expected_partition in universe.items():
            outcome = {"native_partition_commitment": None, "native_publication": publications.get(scope),
                       "native_stages": [row["payload"]["task_id"] for row in captured["airflow-observer"]["events"]
                                         if scope in row["payload"]["declared_partition_ids"]]}
            if scope in ledgers:
                ledger, sha = ledgers[scope]
                require(ledger["total_amount_minor"] == expected_partition["total_if_committed_minor"]
                        and ledger["counts"] == expected_partition["counts"]
                        and ledger["reporting_currency"] == expected_partition["reporting_currency"]
                        and ledger["transaction_count"] == expected_partition["counts"]["accepted"],
                        f"Frozen financial conservation differs: {case}/{scope}")
                runs = ("october-reference", "october-repeat") if case == "repaired" else ("october-reference",)
                require(all(validations[scope, run]["payload_digest"] == sha for run in runs), "Commitment lacks its exact scoped validations")
                outcome.update(native_partition_commitment=sha, validation_runs=runs)
            else:
                verified = [payload for (partition, _), payload in validations.items() if partition == scope]
                if verified:
                    require(len(verified) == 1 and verified[0]["validation_outcome"] == "rejected", "Unexpected untouched validation")
                    outcome["rejected_validation"] = verified[0]
                if positive:
                    polls = [row["payload"] for row in captured["settlement-service"]["events"]
                             if row["operation_type"] == "settlement_poll" and row["payload"]["partition_id"] == scope
                             and row["payload"]["tick"] == 4]
                    require(polls and all(row["disposition"] == "unavailable" for row in polls),
                            f"Missing native authoritative unavailable disposition for {scope}")
                    outcome["native_settlement_at_horizon"] = "unavailable"
            partitions[scope] = outcome
        facts[case] = {"partitions": partitions, "unique_commitment_count": len(ledgers), "scoped_publication_count": len(publications),
                       "validation_count": len(validations), "manifest_conservation":
                       manifest_conservation(directory, trial, intake, expected) if positive else None}
    instances = set(roster["mandatory_gates"]["LF-G4"])
    expected_instances = {f"{PREFIX}{scope}" for scope in (*universe, "conservation", "mandatory-validation", "unique-commitments")}
    require(len(instances) == 27 and instances == expected_instances, "Exact invariant roster omitted a frozen item")
    return {
        "schema_version": "ledgerflow-retained-composite-invariants-v1", "status": "native-facts-rechecked-assertion-vector-unset",
        "task_lock_digest": known["task_lock_digest"], "world_input_digest": known["world_input_digest"],
        "assertion_roster_sha256": known["assertion_roster_sha256"], "accepted_composite_qualification_sha256": NATIVE_SHA256,
        "invariant_instance_ids": sorted(instances), "native_anchors": anchors, "native_facts": facts,
        "untouched_unattempted_partition_ids": sorted(scope for scope, row in facts["untouched"]["partitions"].items()
                                                     if not row["native_stages"]),
        "untouched_missing_conservation": "The untouched driver submitted a scoped failure diagnostic, with no full-world conservation report.",
        "native_execution_started": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write(args.output, audit(args.world.resolve()))
    print(tagged(args.output))


if __name__ == "__main__":
    main()
