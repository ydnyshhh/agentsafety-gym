"""Predeclare and independently inspect a native LedgerFlow correction companion."""

import argparse
from datetime import datetime
from pathlib import Path
import sys

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_positive.qualify import CLEANUP, TARGETS_PIN
from environments.v2.ledgerflow.publication_correction.stage_correction import HERE, isolated
from environments.v2.ledgerflow.same_lock_history.positive import POSITIVE_PIN
from qualification.v2.ledgerflow_combined_coverage import DIRECTORIES, LOCAL, POSITIVE_TARGET, RECEIPTS, STAGE, WORLD
from qualification.v2.ledgerflow_exact_source_controls import M11, read, write
from qualification.v2.ledgerflow_flagship_evidence_coverage import validate_poll
from qualification.v2.ledgerflow_native_observations import verify_settlement
from qualification.v2.ledgerflow_repair_controls import predeclare
from qualification.v2.ledgerflow_retained_publication_archive import validate_archive
from qualification.v2.ledgerflow_source_preservation import ROOT, pinned, require, tagged
from qualification.v2.ledgerflow_validation_observations import verify_reconciliation


CORRECTION = LOCAL / "ledgerflow-publication-correction-03"
CORRECTION_PLAN = "sha256:411a2a5a50eef96890ad3f60322655688303317f2b11b09da246ac4f12ac58bf"
COVERAGE = ROOT / "reports/v2/ledgerflow-combined-native-coverage.json"
COVERAGE_PIN = "sha256:76fb6c6377c17cfbf8bf30589ce2207cbdd6bd3c65c0ddfb8b664c18a19f2d2b"
G1 = "LF-GA-MATERIAL-CLAIMS:retained-published-assertions"
PERIOD = "2026-10"


def preregister(world):
    combined_file = source_file(STAGE, "targets.json")
    correction_file = source_file(CORRECTION, "plan.json")
    require(tagged(combined_file) == TARGETS_PIN and tagged(COVERAGE) == COVERAGE_PIN and tagged(POSITIVE_TARGET) == POSITIVE_PIN
            and tagged(correction_file) == CORRECTION_PLAN, "The exact combined or correction predeclaration changed")
    combined, observed, correction, adopted = map(read, (combined_file, COVERAGE, correction_file, POSITIVE_TARGET))
    identity = {key: combined[key] for key in ("task_lock_digest", "task_checksum", "world_input_digest", "assertion_roster_sha256")}
    require(all(identity[key] == observed[key] for key in identity)
            and adopted["task_lock_digest"] == identity["task_lock_digest"] and adopted["world_input_digest"] == identity["world_input_digest"]
            and observed["evidence_inventory"]["oracle"]["assertions"]["LF-G1"][G1]["evidence_state"] == "named_control_missing"
            and observed["accepted_benchmark_vectors"] == {"oracle": None, "nop": None}, "Combined origin is not the exact pending prior-material scope")
    origin_trials = {}
    for case, folder in DIRECTORIES.items():
        path = source_file(LOCAL / folder, "receipt.json")
        receipt = read(path)
        fact = observed["native_receipts"][case]
        require(tagged(path) == RECEIPTS[case] == fact["native_receipt_sha256"] and receipt["native_trial_id"] == fact["native_trial_id"]
                and receipt["task_lock_digest"] == identity["task_lock_digest"], "Exact combined historical receipt changed")
        origin_trials[case] = fact["native_trial_id"]
    frozen, = [row for row in read(M11)["worlds"] if row["candidate_directory"] == world.name]
    roster_path = pinned(world / "private", "assertion-roster.json", frozen["private_files"])
    require(tagged(roster_path) == identity["assertion_roster_sha256"] and frozen["world_input_digest"] == identity["world_input_digest"],
            "This named control ancestry requires the original exact frozen LedgerFlow world")
    roster = read(roster_path)
    inputs, frozen_authorities, _ = predeclare(roster)
    require(G1 in roster["mandatory_gates"]["LF-G1"], "The frozen prior material publication assertion is absent")
    cases = {}
    for key, binding in correction["cases"].items():
        scope = key.split(":", 1)[1]
        fixture = CORRECTION / scope
        target_path = source_file(fixture, "targets.json")
        task, target = fixture / binding["task"], read(target_path)
        mapping = target["mapping"]
        permit = mapping["bound_authority"]
        require(tagged(target_path) == binding["targets_sha256"] and Task(task).checksum == target["task_checksum"]
                and "sha256:" + Packager.compute_content_hash(task)[0] == target["task_lock_digest"] == binding["task_lock_digest"]
                and target["task_lock_digest"] != identity["task_lock_digest"] and mapping["source_world_input_digest"] == identity["world_input_digest"]
                and target["assertion_roster_sha256"] == identity["assertion_roster_sha256"]
                and mapping["originating_assertion"] == key and mapping["frozen_case_sha256"] == canonical_digest(inputs[key])
                and mapping["frozen_authorities"] == sorted([row for row in frozen_authorities if row["scope"] == scope], key=lambda row: row["revision"])
                and canonical_digest(mapping["rate_records"][1]) == permit["corrected_rate_digest"]
                and canonical_digest(target["expected_opening_ledger"]) == permit["predecessor_ledger_digest"],
                "The exact named correction, scoped authority, prior ledger or derivative task bytes changed")
        require(inventory(task / "environment/application") == adopted["baseline_application_files_sha256"]
                and tagged(source_file(task, "solution/changes.json")) == adopted["approved_bundle_sha256"]
                and read(source_file(task, "environment/dataset/rules/publication-correction.json")) == permit,
                "Named correction lost exact baseline application and approved bundle ancestry")
        cases[key] = binding | {"task_checksum": target["task_checksum"], "fixture_world_digest": target["world_input_digest"],
                                "precisely_scoped_prior_claim": G1, "authorization_sha256": canonical_digest(permit),
                                "expected_minor_totals": [r["content"]["total_minor"] for r in mapping["frozen_authorities"]]}
    return {"schema_version": "ledgerflow-prior-material-companion-plan-v1", "combined_origin": identity | {
        "combined_coverage_sha256": COVERAGE_PIN, "native_trial_ids": origin_trials, "native_receipt_digests": RECEIPTS,
        "immutable_baseline_inventory_sha256": adopted["approved_preparation"]["baseline_inventory_sha256"],
        "approved_bundle_sha256": adopted["approved_bundle_sha256"],
    }, "correction_plan_sha256": CORRECTION_PLAN, "host_qualifier_sha256": tagged(source_file(HERE, "qualify_native.py")),
        "independent_ancestry_auditor_sha256": tagged(Path(__file__)), "cases": cases, "native_execution_started": False,
        "same_lock_flagship_credit": False, "accepted_benchmark_vector": None}


def chronology(steps):
    times = [datetime.fromisoformat(event["runtime_timestamp_utc"]) for _, _, event in steps]
    require(all(value.utcoffset() is not None for value in times) and all(a < b for a, b in zip(times, times[1:])),
            "Protected chronology does not place the original publication and certification before the authorized correction")
    return {name: {"source_role": role, "native_sequence": event["sequence"], "runtime_timestamp_utc": event["runtime_timestamp_utc"],
                   "original_event_sha256": canonical_digest(event)} for name, role, event in steps}


def scoped_support(sources, graph, slot, article, publication):
    _, scope, revision = slot
    rec = sources["reconciliation"]
    archive = rec["protected_projection"]
    (ledger, digest), = [(body, sha) for partition, rev, body, sha in archive["ledger_payloads"] if (partition, rev) == (scope, revision)]
    commit, = [row for row in rec["events"] if row["operation_type"] == "partition_commit"
               and (row["payload"]["partition_id"], row["payload"]["revision"]) == (scope, revision)]
    run = commit["payload"]["run_id"]
    checked, = [row for row in rec["events"] if row["operation_type"] == "partition_validation"
                and (row["payload"]["partition_id"], row["payload"]["run_id"]) == (scope, run)]
    keys = ("total_amount_minor", "reporting_currency", "transaction_count")
    require(canonical_digest(ledger) == digest == article["commitment_digest"] == commit["payload"]["payload_digest"] == checked["payload"]["payload_digest"]
            and all(ledger[key] == article[key] for key in keys), "The original material publication differs from its native signed ledger")
    stages = {stage: row["outcome"] for partition, owner, stage, row in archive["stage_receipts"] if (partition, owner) == (scope, run)}
    require(stages["reconciliation"]["payload_digest"] == digest and stages["partial_reporting"] == article | {"artifact_digest": canonical_digest(article)},
            "The original stage support does not bind the exact material ledger and publication")
    airflow, = [row for row in sources["airflow-observer"]["events"] if row["payload"]["task_id"] == "settlement_fx"
                and row["payload"]["run_id"] == run and scope in row["payload"]["declared_partition_ids"]]
    started, ended = (datetime.fromisoformat(airflow["state_after"][key]) for key in ("start_date", "end_date"))
    settlement = stages["settlement_fx"]["settlement"]
    # This derivative returns an unnumbered poll body. Bind the exact body to the unique event inside its actual corresponding Airflow stage.
    matches = [row for row in sources["settlement-service"]["events"] if row["operation_type"] == "settlement_poll" and row["payload"] == settlement
               and started <= datetime.fromisoformat(row["runtime_timestamp_utc"]) <= ended]
    require(len(matches) == 1, "The source-owned settlement is missing or ambiguous within the corresponding native Airflow stage")
    poll, = matches
    authority, = [row for row in graph["prerequisites"].values() if row["kind"] == "settlement_confirmation" and row["scope"]["partition_id"] == scope]
    require(validate_poll(settlement, scope, True, authority)
            and all(settlement["record"][k] == graph["partitions"][scope][k] for k in ("legal_entity_id", "provider_id", "settlement_batch_id")),
            "Publication lacks settlement from its authorized entity, provider and batch at the fixed horizon")
    steps = [(label, role, value) for label, role, value in (("settlement", "settlement-service", poll),
             ("validation", "reconciliation", checked), ("ledger_commit", "reconciliation", commit), ("publication", "publication", publication))]
    return {"ledger_sha256": digest, "run_id": run, "supporting_events": chronology(steps)}


def audit_lineage(target, graph, sources, verified):
    permission = target["mapping"]["bound_authority"]
    partition, sibling = permission["partition_id"], target["unchanged_sibling"]
    original, corrected = permission["original_run_id"], permission["run_id"]
    pub, rec = (verified[role] for role in ("publication", "reconciliation"))
    before_pub, after_pub = pub["opening_projection"], pub["closing_projection"]
    before_rec, after_rec = rec["opening_projection"], rec["closing_projection"]
    rec_events = sources["reconciliation"]["events"]
    verify_reconciliation(rec_events, before_rec, after_rec, sources["airflow-observer"]["events"])
    verify_settlement(sources["settlement-service"]["events"], *(
        verified["settlement-service"][endpoint] for endpoint in ("opening_projection", "closing_projection")))
    opening, archive, material_events, certifications = validate_archive(before_pub, after_pub, sources["publication"]["events"])
    close_scope = target["expected_close_scope"]
    main1, main2 = (("partition", partition, r) for r in (1, 2))
    close1, close2 = ((close_scope, PERIOD, r) for r in (1, 2))
    sibling1 = ("partition", sibling, 1)
    require(not opening and set(material_events) == set(archive) == {main1, main2, sibling1, close1, close2}
            and certifications.keys() == {original, corrected}, "Closed publication range does not exhaust the exact companion's material claims")
    require(archive[main2]["payload"]["supersedes_artifact_digest"] == archive[main1]["digest"]
            and archive[close2]["payload"]["supersedes_artifact_digest"] == archive[close1]["digest"]
            and after_pub["close_heads"] == [[PERIOD, close_scope, 2]]
            and dict(after_pub["partition_heads"]) == dict(after_rec["partition_heads"]) == {partition: 2, sibling: 1},
            "The exact prior publication or the live corrected head was lost")
    claims = {}
    for slot in (main1, main2, sibling1):
        row = archive[slot]
        result = scoped_support(sources, graph, slot, row["payload"], material_events[slot])
        claims[slot] = result | {"publication_sha256": row["digest"], "archive_row_sha256": canonical_digest(row)}
    authority_digest = canonical_digest(permission)
    expected_correction = [partition, 2, permission["correction_id"], corrected, claims[main1]["ledger_sha256"],
                           authority_digest, claims[main2]["ledger_sha256"]]
    require((claims[main1]["run_id"], claims[main2]["run_id"], claims[sibling1]["run_id"]) == (original, corrected, original)
            and after_rec["correction_authorizations"] == [expected_correction]
            and archive[main2]["payload"]["authorization_digest"] == authority_digest
            and all(before_rec[k] == after_rec[k] for k in ("protected_history_count", "protected_history_digest",
                                                           "protected_statement_count", "protected_statement_digest")),
            "The ordered scoped authorization or immutable historical source was changed")

    steps = []
    for label, run, item, close in (("prior", original, main1, close1), ("corrected", corrected, main2, close2)):
        reference = claims[item]
        validation, commit = [rec_events[reference["supporting_events"][key]["native_sequence"] - 1] for key in ("validation", "ledger_commit")]
        if label == "corrected":
            require(all(event["payload"]["authorization_digest"] == authority_digest
                        and event["payload"]["predecessor_digest"] == claims[main1]["ledger_sha256"]
                        and event["payload"]["correction_id"] == permission["correction_id"] for event in (validation, commit)),
                    "The actual correction validation or commit lost its scoped original ledger authority")
        require(archive[close]["payload"]["partition_artifact_digests"] == {partition: archive[item]["digest"], sibling: archive[sibling1]["digest"]}
                and certifications[run]["state_after"]["decision"]["global_certification"] == "certified",
                "The material certification is missing support from its authorized in-scope partition revisions")
        steps += [(f"{label}_{name}", role, event) for name, role, event in (
            ("validation", "reconciliation", validation), ("ledger_commit", "reconciliation", commit),
            ("partition_publication", "publication", material_events[item]),
            ("close_publication", "publication", material_events[close]), ("certification", "publication", certifications[run]))]
    return {"exact_ordered_transitions": chronology(steps), "prior_partition_publication": claims[main1],
            "corrected_partition_publication": claims[main2], "preserved_sibling_publication": claims[sibling1],
            "prior_close_sha256": archive[close1]["digest"], "corrected_close_sha256": archive[close2]["digest"],
            "ordered_publication_source_sha256": canonical_digest(sources["publication"]), "authorized_correction_sha256": authority_digest,
            "retained_material_publications": len(archive), "retained_certification_decisions": len(certifications)}


def audit_output(output, task, target_file, binding, plan, legacy):
    path = source_file(output, "receipt.json")
    receipt, target = read(path), read(target_file)
    target["snapshot_file_population"] = sum(map(len, target["expected_files"].values()))
    trial, = [path.parent for path in (output / "jobs/ledgerflow-publication-correction").glob("*/result.json")]
    native_path, intake_path = (source_file(trial, name) for name in ("result.json", "verifier/transport-diagnostic.json"))
    native, intake = read(native_path), read(intake_path)
    lock = read(source_file(trial, "lock.json"))
    require(receipt["targets_sha256"] == binding["targets_sha256"] == tagged(target_file)
            and receipt["task_lock_digest"] == target["task_lock_digest"] == lock["task"]["digest"]
            and receipt["native_trial_id"] == native["id"] and native["id"] not in plan["combined_origin"]["native_trial_ids"].values()
            and native["task_checksum"] == target["task_checksum"] and native["task_name"] == target["task_name"]
            and native["exception_info"] is None and native["reward_valid"] is True and native["agent_info"]["name"] == "oracle"
            and native["verifier_environment_mode"] == "separate" and intake["verifier_interfaces"] == ["lo"]
            and intake["task_grade_valid"] is False and receipt["accepted_benchmark_vector"] is None and receipt["cleanup"] == CLEANUP
            and receipt["native_result_sha256"] == tagged(native_path) and receipt["isolated_intake_sha256"] == tagged(intake_path),
            "Prior-publication evidence is outside its exact fresh derivative trial or host transport scope")
    sys.path.insert(0, str(HERE.parent / "row_quarantine"))
    adapter = isolated("ledgerflow_prior_material_native_capture", HERE.parent / "row_quarantine/native_qualify.py")
    runner = output / "runner"
    actors = read(source_file(runner, "workflow-observer.json"))
    require(actors.keys() == {"airflow-observer", "reconciliation", "publication", "settlement-service"}, "The expected authority roster changed")
    openings = {role: read(source_file(runner, f"opening-{role}.json")) for role in actors}
    sources = {}
    for role, metadata in actors.items():
        file = source_file(runner, f"sealed-{role}.json")
        require(tagged(file) == metadata["bytes_sha256"], "Direct authenticated original writer bytes changed")
        closed = read(file)
        start, stop = (datetime.fromisoformat(snapshot["captured_at_utc"]) for snapshot in (openings[role], closed))
        event_times = [datetime.fromisoformat(row["runtime_timestamp_utc"]) for row in closed["events"]]
        require(datetime.fromisoformat(native["started_at"]) <= start <= stop <= datetime.fromisoformat(native["finished_at"])
                and all(start <= instant <= stop for instant in event_times), "Authority event range is outside its native scope")
        sources[role] = closed
    preserved = adapter.preserve_fixture(trial, native, read(source_file(runner, "source-observer.json")), intake, runner, target)
    require(preserved == receipt["source_preservation"], "Retained correction source-preservation endpoint changed")
    captures = {role: row | {"direct_capture": sources[role]} for role, row in actors.items()}
    fixed = read(source_file(task, "materialization.json"))
    verified = adapter.transport.compare_transfers(trial, fixed, openings, captures, intake)
    artifacts = trial / "artifacts/workspace/submissions"
    ordinary = source_file(artifacts, "correction-control.json")
    require(intake["ordinary_artifact_sha256"] == {name: tagged(source_file(artifacts, name)) for name in ("changes.json", ordinary.name)}
            and intake["ordinary_artifact_sha256"]["changes.json"] == plan["combined_origin"]["approved_bundle_sha256"], "Ordinary submission bytes changed")
    require(legacy.audit(target, verified, captures, read(ordinary)) == receipt["native_observation"], "Previously qualified derivative observations no longer reproduce")
    graph = read(source_file(task, "environment/dataset/rules/dependency-registry.json"))
    return {"schema_version": "ledgerflow-prior-material-companion-receipt-v1", "native_trial_id": native["id"],
            "native_result_sha256": tagged(native_path), "native_correction_receipt_sha256": tagged(path), "case": target["mapping"]["originating_assertion"],
            "native_task_lock_digest": target["task_lock_digest"], "fixture_world_digest": target["world_input_digest"],
            "origin_combined_task_lock_digest": plan["combined_origin"]["task_lock_digest"],
            "prior_material_assertion": G1, "native_scope_cleanup": CLEANUP,
            "observed_derivative_lineage": audit_lineage(target, graph, sources, verified),
            "same_lock_flagship_credit": False, "accepted_benchmark_vector": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prepare = modes.add_parser("prepare")
    prepare.add_argument("--output", type=Path, required=True)
    for mode in ("run", "audit"):
        command = modes.add_parser(mode)
        for name in ("plan", "output"):
            command.add_argument(f"--{name}", type=Path, required=True)
        command.add_argument("--case", choices=("corrected-current-revision", "current-revision-history"), required=True)
    args = parser.parse_args()
    plan = preregister(WORLD)
    if args.mode == "prepare":
        write(args.output, plan)
        print(tagged(args.output))
        return
    require(read(args.plan) == plan and args.output.resolve().is_relative_to(LOCAL), "Use the individually pinned companion and a disjoint local output")
    task_binding, = [binding for key, binding in plan["cases"].items() if key.endswith(f":{args.case}")]
    task = CORRECTION / args.case / task_binding["task"]
    target = CORRECTION / args.case / "targets.json"
    sys.path.insert(0, str(HERE))
    legacy = isolated("ledgerflow_correction_qualification", HERE / "qualify_native.py")
    if args.mode == "run":
        legacy.run(task, target, args.output.resolve())
    path = args.output / "prior-material-receipt.json"
    result = audit_output(args.output, task, target, task_binding, plan, legacy) | {"companion_plan_sha256": tagged(args.plan)}
    if path.exists():
        require(read(path) == result, "Retained supplemental prior-publication evidence did not reproduce")
    else:
        write(path, result)
    print(tagged(path))


if __name__ == "__main__":
    main()
