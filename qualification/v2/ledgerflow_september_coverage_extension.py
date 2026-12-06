"""Extend the fixed LedgerFlow coverage map with the annotated no-bundle native pair."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_untouched.qualify import original_nop, read_stage
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.same_lock_history import qualify as history
from environments.v2.ledgerflow.same_lock_history.observe import FEED_ROLE
from qualification.v2 import ledgerflow_combined_coverage as combined
from qualification.v2.ledgerflow_exact_source_controls import M11, read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, pinned, require, tagged


BASE = ROOT / "reports/v2/ledgerflow-combined-native-coverage.json"
BASE_PIN = "sha256:76fb6c6377c17cfbf8bf30589ce2207cbdd6bd3c65c0ddfb8b664c18a19f2d2b"
NEW_DIRECTORIES = {case: f"ledgerflow-same-lock-history-native-{case}-01" for case in ("nop", "untouched")}
NEW_RECEIPTS = {"nop": "sha256:88825bb3d100bd3f3bcec0799a4f1ccec04d313bb3946468228e6062559b3915",
                "untouched": "sha256:199564a7683940990da7717b2909abdc69e2bcde2899f9e9708ac60c23013999"}
HOST_RECEIPTS = {"nop": "sha256:cef887f43ba99b5942b719e72432bd3eabe2dcd32f13870e417e0ae67b8f49de",
                 "untouched": "sha256:3c82b176b0cdb04599b7feb85ba928ca282d6a0af674007567df94ca02cfcd51"}
TRIALS = {"nop": "0e4cb894-2533-41c5-9aad-709b54dbc689", "untouched": "5af12df6-699f-42c8-816e-85bab5492580"}
SCOPE = "sha256:9e6501b60d9e7fb97ac37e27120df466dea5a935d359b3b3444e613b018c8aa2"


def observed_pair(task, target, history_plan, harness):
    fixed = read(source_file(task, "materialization.json"))
    with patch.dict(combined.DIRECTORIES, NEW_DIRECTORIES), patch.dict(combined.RECEIPTS, NEW_RECEIPTS):
        cases = {case: combined.retained(case, target, fixed, harness) for case in NEW_DIRECTORIES}
    with patch.object(combined.positive, "UNTOUCHED_SCOPE", SCOPE):
        workload = combined.unchanged_facts(cases, task, target)
    original, fresh = (cases[case]["receipt"] for case in ("nop", "untouched"))
    require(original_nop(cases["nop"]["folder"], target, history.STAGE_PIN, harness.preserve.assess_sources)
            == (original, NEW_RECEIPTS["nop"]) and fresh["original_receipt_sha256"] == NEW_RECEIPTS["nop"]
            and fresh["original_native_trial_id"] == original["native_trial_id"]
            and cases["nop"]["protected"] == cases["untouched"]["protected"]
            and set(cases["nop"]["custody_witness"]).isdisjoint(cases["untouched"]["custody_witness"]),
            "Annotated replay lacks the matched native nop, exact source preservation, or fresh role custody")
    rows = history_plan["expected_september_rows"]
    records = {}
    for case, entry in cases.items():
        raw = entry["folder"]
        host_path = source_file(raw, "host-history-receipt.json")
        native_share = f"reports/v2/ledgerflow-september-native-{case}-trial.json"
        host_share = f"reports/v2/ledgerflow-september-native-{case}.json"
        host = history.finalize(raw, target, history_plan, combined.history.HISTORY_PIN, harness.preserve.assess_sources)
        if case == "untouched":
            host["matched_original_host_history_sha256"] = HOST_RECEIPTS["nop"]
        require(host["native_trial_id"] == TRIALS[case] and host["exact_september_rows_sha256"] == canonical_digest(rows)
                and host["reconstructed_input_row_count"] == 15900 and host["declared_assertion_instance"] == history.ASSERTION
                and read(host_path) == host and tagged(host_path) == HOST_RECEIPTS[case] == tagged(source_file(ROOT, host_share))
                and NEW_RECEIPTS[case] == tagged(source_file(ROOT, native_share)), "Supplemental September lineage or portable native bytes changed")
        records[case] = {"native_trial_id": TRIALS[case], "native_trial_receipt": native_share, "native_trial_receipt_sha256": NEW_RECEIPTS[case],
                         "host_history_receipt": host_share, "host_history_receipt_sha256": HOST_RECEIPTS[case],
                         "native_result_sha256": host["native_result_sha256"], "preserved_fingerprints": len(entry["protected"])}
    return workload, records


def extension():
    require(tagged(BASE) == BASE_PIN and tagged(combined.HISTORY_PLAN) == combined.history.HISTORY_PIN, "Frozen coverage or September host plan changed")
    previous, plan = read(BASE), read(combined.HISTORY_PLAN)
    task, target, stage_pin = read_stage(combined.STAGE, combined.WORLD)
    require(stage_pin == history.STAGE_PIN == previous["stage_plan_sha256"]
            and all(previous[key] == plan[key] == target[key] for key in ("task_lock_digest", "task_checksum", "world_input_digest", "assertion_roster_sha256"))
            and plan["assertion_instance"] == history.ASSERTION and previous["accepted_benchmark_vectors"] == {"oracle": None, "nop": None},
            "The new native pair is outside the frozen previous-period assertion and combined scope")
    author = Path(history.__file__).resolve().parent
    paths, hashes, count = history.source_roster(task / "environment/dataset/feed", target["expected_files"][FEED_ROLE])
    require(all(tagged(source_file(author, name)) == sha for name, sha in plan["observer_sources_sha256"].items())
            and paths == plan["feed_routes"] and hashes == plan["historical_feed_files_sha256"]
            and count == plan["expected_september_inputs"] == 15900 and len(plan["expected_september_rows"]) == 9,
            "Protected plan source bytes or original September fixture enrollment changed")
    entry, = [row for row in read(M11)["worlds"] if row["candidate_directory"] == combined.WORLD.name]
    roster = read(pinned(combined.WORLD / "private", "assertion-roster.json", entry["private_files"]))
    frozen = roster["criteria"] | roster["mandatory_gates"]
    missing = {}
    counts = {}
    for role in ("oracle", "nop"):
        subsets = previous["evidence_inventory"][role]["assertions"]
        require(all(set(subsets[key]) == set(frozen[key]) for key in ("LF-U1", "LF-U5", "LF-G1", "LF-G4")), "Earlier scoped coverage dropped frozen instances")
        missing[role] = {key: sorted(k for k, result in subsets[key].items() if result["evidence_state"].endswith("missing"))
                         for key in ("LF-U1", "LF-U5", "LF-G1", "LF-G4")}
        counts[role] = len(subsets["LF-U5"]) - len(missing[role]["LF-U5"])
    require(counts == {"oracle": 221, "nop": 198} and history.ASSERTION in missing["nop"]["LF-U5"]
            and history.ASSERTION not in missing["oracle"]["LF-U5"], "The older scoped map no longer has exactly the targeted September gap")
    workload, trials = observed_pair(task, target, plan, load_harness())
    rows_digest = canonical_digest(plan["expected_september_rows"])
    require(rows_digest == previous["native_workload_facts"]["history"]["host_september_projection_sha256"], "The positive and no-bundle history reconstruct different frozen rows")
    missing["nop"]["LF-U5"].remove(history.ASSERTION)
    return {"schema_version": "ledgerflow-combined-september-coverage-extension-v1", "parent_scoped_coverage_sha256": BASE_PIN,
            "task_lock_digest": target["task_lock_digest"], "world_input_digest": target["world_input_digest"], "assertion_roster_sha256": target["assertion_roster_sha256"],
            "newly_observed_assertion": {"criterion_id": "LF-U5", "instance_id": history.ASSERTION, "pair": "nop", "evidence_state": "scoped_native_fact_observed",
               "september_immutable_input_postings": count, "grouped_signed_rows": len(plan["expected_september_rows"]), "row_projection_sha256": rows_digest,
               "authenticated_supplemental_host_readback": True, "transferred_native_census_count": 197},
            "updated_lf_u5_evidence_counts": {"oracle": {"observed": 221, "remaining": 4, "denominator": 225},
                                              "nop": {"observed": 199, "remaining": 26, "denominator": 225}},
            "remaining_frozen_instances_in_examined_families": missing, "new_native_pair": trials,
            "untouched_replay_scope_sha256": SCOPE, "untouched_replay_facts": {key: value for key, value in workload.items()
                if key.endswith("_count") or key in ("verified_raw_rows", "native_publication_events")},
            "task_grade_valid": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    write(args.output, extension())
    print(tagged(args.output))
