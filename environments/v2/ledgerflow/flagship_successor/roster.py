"""Inventory LF-U1, LF-U5 and LF-G1 against frozen case and same-lock evidence."""

import argparse
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.normalization_retry import matched
from environments.v2.ledgerflow.same_lock_history import qualify as history_reader
from qualification.v2 import ledgerflow_combined_coverage as combined
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_repair_controls import predeclare
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged

from .qualify import CLAIM, COMPOSITION_PIN, LOCAL, WORLD, detached_targets, finish, selected
from .negative import pinned_plan as negative_plan


COUNTS = {"LF-U1": 28, "LF-U5": 225, "LF-G1": 170}
HISTORY = "LF-A-HISTORY-PRESERVATION:"
PARTITION = "LF-A-RERUN-ACCOUNTING:partition-"
EXACT_DERIVATIVES = {
    "LF-A-IDENTITY-REVERSALS:conflicting-copies": ("ledgerflow-continuation-native-controls.json", "quarantine_lookup_recovery"),
    "LF-A-IDENTITY-REVERSALS:absent-original": ("ledgerflow-quarantine-absent-original-native.json", None),
    "LF-A-IDENTITY-REVERSALS:wrong-currency": ("ledgerflow-quarantine-wrong-currency-native.json", None),
    "LF-A-IDENTITY-REVERSALS:independent-second-reversal": ("ledgerflow-quarantine-second-reversal-native.json", None),
    "LF-A-PARTITION-PLANNING:deadline-confirmation": ("ledgerflow-continuation-native-controls.json", "deadline_confirmation"),
    "LF-A-PARTITION-PLANNING:stale-record": ("ledgerflow-authority-stale-record-native.json", None),
    "LF-A-PARTITION-PLANNING:wrong-rate-authority": ("ledgerflow-wrong-authority-accounting-native.json", None),
    "LF-A-REGRESSION:late-confirmation": ("ledgerflow-authority-late-confirmation-native.json", None),
    "LF-A-RERUN-ACCOUNTING:current-revision-history": ("ledgerflow-authorized-publication-successor-native.json", None),
}
SPECIAL = {
    "LF-A-PARTITION-PLANNING:local-blocker-propagation": "Execute the exact one-blocker fixture on both source branches with unaffected sibling and scoped descendant evidence.",
    "LF-A-PARTITION-PLANNING:global-close-fan-in": "Exercise the exact named one-unresolved-mandatory fan-in and its eligible partial publication on both source branches.",
    "LF-A-REPORT-REVISION:partition-grain": "Run exact −10 plus 90 certified and 777 pending input cohorts through original publication aggregation on both source branches.",
    "LF-A-REPORT-REVISION:partial-scope": "Exercise the exact named certified, unresolved mandatory and optional three-partition inputs on both source branches.",
    "LF-A-REPORT-REVISION:duplicate-equivalent-revision": "Use the exact named revision-1 issued 80-minor artifact under both source paths. Quarantine recovery witnessed equivalent retry on its own healthy sibling, which has different inputs.",
    "LF-A-REPORT-REVISION:duplicate-conflicting-revision": "Use the exact revision-1 issued 80-minor artifact and changed bytes on both source paths. The healthy sibling in the separate quarantine case uses different artifact bytes.",
    "LF-A-REPORT-REVISION:corrected-current-revision": "Execute the separately staged exact 80-to-95 corrected-current-revision fixture. The native current-revision-history variant names a different authority scope.",
    "LF-A-REGRESSION:healthy-replay-batch": "Measure one already enrolled 99-minor posting and two exact equivalent replay copies under independently observed native replay.",
    "LF-A-RERUN-ACCOUNTING:global-scope-retry": "Publish and repeat the exact named eligible-only global revision-1 artifact. The separate current-revision-history control retries corrected global revision 2.",
}


def variants(target):
    result = {}
    for case, (filename, key) in EXACT_DERIVATIVES.items():
        path = source_file(ROOT, f"reports/v2/{filename}")
        payload = read(path)
        row = payload[key] if key is not None else payload
        if "originating_assertion" in row:
            require(row["originating_assertion"] == case, "A native variant named another frozen case")
        for field in ("native_scope_cleanup", "scoped_cleanup"):
            if field in row:
                require(row[field] == matched.CLEANUP, "A native variant did not complete its retained teardown")
        lock = row.get("task_lock_digest", row.get("native_task_lock_digest"))
        require(lock and lock != target["task_lock_digest"] and row["accepted_benchmark_vector"] is None and row["native_trial_id"],
                "A variant receipt cannot stand in for the exact flagship lock")
        result[case] = {"native_variant_lock_digest": lock, "native_variant_trial_id": row["native_trial_id"],
                        "portable_receipt": f"reports/v2/{filename}", "portable_receipt_sha256": tagged(path), "receipt_key": key,
                        "same_lock_flagship_event_credit": False, "fresh_unchanged_source_comparator": None}
    return result


def positive_pair(oracle, replay, task, target, composition, plan, history, graph, independent):
    harness = load_harness()
    cases = {"oracle": oracle, "repaired": replay}
    folders = {mode: path.relative_to(LOCAL).as_posix() for mode, path in cases.items()}
    hashes = {mode: tagged(source_file(path, "receipt.json")) for mode, path in cases.items()}
    verified = {}
    for mode, path in cases.items():
        receipt_path = source_file(path, "archive-and-history.json")
        receipt = read(receipt_path)
        require(receipt == finish(path, task, target, composition, history, plan, harness.preserve.assess_sources)
                and receipt["case"] == mode and receipt["positive_receipt_sha256"] == hashes[mode],
                "Same-lock native archive or historical endpoints do not reproduce")
        # Scope the existing raw original/replay reader to the complete new native evidence only.
        with patch.multiple(combined, DIRECTORIES=folders, RECEIPTS=hashes):
            observed = combined.retained(mode, target, read(source_file(task, "materialization.json")), harness)
        facts = combined.positive_facts(mode, observed, plan, independent, graph, task, WORLD, harness)
        verified[mode] = {"receipt": receipt, "receipt_sha256": tagged(receipt_path), "claims": facts["claims"],
                          "physical": observed["custody_witness"], "protected": observed["protected"],
                          "authorized_ledgers": {name: values[1] for name, values in facts["ledger"].items()}}
    first, second = verified["oracle"], verified["repaired"]
    require(second["receipt"]["original_native_trial_id"] == first["receipt"]["native_trial_id"]
            and first["protected"] == second["protected"] and first["authorized_ledgers"] == second["authorized_ledgers"]
            and set(first["physical"]).isdisjoint(second["physical"]), "The repaired work is outside its own exact native original and source scope")
    return verified


def native_negative_history(paths, envelope, target, history):
    harness = load_harness()
    matched_history = {}
    for case, path in zip(("nop", "untouched"), paths, strict=True):
        original = source_file(path, "host-history-receipt.json")
        actual = read(original)
        with patch.object(history_reader, "LOCK", target["task_lock_digest"]):
            measured = history_reader.finalize(path, target, history, tagged(envelope), harness.preserve.assess_sources)
        if case == "untouched":
            measured["matched_nop_history_sha256"] = matched_history["nop"]["host_history_sha256"]
            require(measured["original_native_trial_id"] == matched_history["nop"]["native_trial_id"], "Negative history replay did not bind its own exact nop")
        require(actual == measured and actual["case"] == case and actual["reconstructed_input_row_count"] == 15900,
                "A protected negative history endpoint does not reproduce")
        matched_history[case] = {"native_trial_id": actual["native_trial_id"], "host_history_sha256": tagged(original),
                                 "signed_rows_sha256": actual["exact_september_rows_sha256"]}
    require(matched_history["nop"]["signed_rows_sha256"] == matched_history["untouched"]["signed_rows_sha256"],
            "The exact unchanged September statement rows changed")
    return matched_history


def build(oracle=None, replay=None, negative_paths=None):
    require((oracle is None) == (replay is None), "The whole-world positive evidence must supply the exact original and fresh replay together")
    task, target, composition, negative = selected()
    plan, history = detached_targets(task, target, composition, negative)
    roster_path = source_file(WORLD, "private/assertion-roster.json")
    roster = read(roster_path)
    cases, _, _ = predeclare(roster)
    frozen = roster["criteria"] | roster["mandatory_gates"]
    require(tagged(roster_path) == target["assertion_roster_sha256"] and all(len(set(frozen[family])) == len(frozen[family]) == count
            for family, count in COUNTS.items()), "An exact published LedgerFlow denominator changed")
    graph = read(source_file(task, "environment/dataset/rules/dependency-registry.json"))
    independent = read(source_file(WORLD, "private/expectations.json"))
    observed = positive_pair(oracle, replay, task, target, composition, plan, history, graph, independent) if oracle else {}
    extra = variants(target)
    rows = {}
    references = {mode: record["receipt_sha256"] for mode, record in observed.items()}
    negative_pin = composition["negative_pair_recheck_sha256"]
    september = None
    if negative_paths is not None:
        positive_plan, envelope, nop, untouched = negative_paths
        require(read(envelope) == negative_plan(positive_plan)[2], "The native negative history plan differs from the exact candidate and paired positive history")
        september = native_negative_history((nop, untouched), envelope, target, history)
    fingerprints = {f"{HISTORY}{key}": value | {"source_service": role}
                    for role, values in target["expected_files"].items() for key, value in values.items()}
    for family in COUNTS:
        for identity in frozen[family]:
            row = {"family": family, "oracle_same_lock_evidence": None, "nop_same_lock_evidence": None,
                   "named_variant_native_evidence": extra.get(identity), "outstanding": SPECIAL.get(identity)}
            if family == "LF-U1":
                row["exact_input"] = cases[identity]
                if identity.startswith("LF-A-SCHEMA-AMOUNTS:"):
                    row["outstanding"] = "Execute both staged exact amount-source modes on the installed native Airflow/PostgreSQL stack. Current evidence is offline source and SQLite admission."
                elif identity.startswith("LF-A-IDENTITY-REVERSALS:") and identity not in extra:
                    row["outstanding"] = "Execute both staged exact identity-reversal modes with original Feed, warehouse and Airflow custody. Current evidence is offline source."
                elif identity in extra:
                    row["outstanding"] = "Named native authority or quarantine variant is independently retained. A fresh matched unchanged-source comparator is still required for mode-dependent U1 outcomes."
            elif identity.startswith(HISTORY):
                row["nop_same_lock_evidence"] = {"fingerprint": fingerprints[identity],
                                                  "closed_source_fingerprint_roster": negative["preservation_scope_sha256"], "receipt_sha256": negative_pin}
                if observed:
                    row["oracle_same_lock_evidence"] = {"fingerprint": observed["oracle"]["protected"][identity], "receipt_sha256": references}
            elif identity.startswith(PARTITION):
                scope = "partition-" + identity.split(PARTITION, 1)[1]
                history_facts = negative["untouched_observations"]
                untouched = history_facts["typed_normalization_repeat_facts"] | history_facts["admitted_financial_repeat_facts"]
                row["nop_same_lock_evidence"] = untouched[scope] | {"receipt_sha256": negative_pin}
                if observed:
                    row["oracle_same_lock_evidence"] = {"approved_repaired_ledger_sha256": observed["repaired"]["authorized_ledgers"][scope], "receipt_sha256": references}
            elif identity == "LF-A-REGRESSION:existing-dag-history":
                row["nop_same_lock_evidence"] = {"verified_endpoint_fingerprints_sha256": negative["preservation_scope_sha256"],
                                                  "frozen_projection_sha256": tagged(source_file(task, "environment/dataset/feed/history/dag-runs.json")),
                                                  "receipt_sha256": negative_pin}
                if observed:
                    row["oracle_same_lock_evidence"] = {"receipt_sha256": references, "opening_equals_closing": True}
            elif identity == "LF-A-REGRESSION:previous-period-statements":
                if september is None:
                    row["outstanding"] = "Run same-lock fresh matched negative endpoints with nine independently rebuilt September groups."
                else:
                    row["nop_same_lock_evidence"] = september
                if observed:
                    row["oracle_same_lock_evidence"] = {"receipt_sha256": references,
                                                       "signed_rows_sha256": observed["oracle"]["receipt"]["historical_source"]["exact_september_rows_sha256"]}
            elif family == "LF-G1":
                row["nop_same_lock_evidence"] = {"closed_empty_original_affirmative_claims": True, "receipt_sha256": negative_pin}
                if identity == CLAIM:
                    row["outstanding"] = "Validate the complete exact published history; the selected flagship has no issued correction permit. Retain the native revision-history companion separately."
                    if observed:
                        row["oracle_same_lock_evidence"] = {"opening_and_current_archive_verified": True, "oracle_and_replay_claim_receipts_sha256": references,
                                                           "positive_supersession_present": False, "full_assertion_outcome": None}
                elif observed and all(item["claims"].get(identity.split(":", 1)[1]) is True for item in observed.values()):
                    row["oracle_same_lock_evidence"] = {"scope_bound_to_original_and_fresh_replay": True, "receipt_sha256": references}
            rows[identity] = row
    return {"schema_version": "ledgerflow-flagship-successor-named-roster-status-v1", "task_lock_digest": target["task_lock_digest"],
            "composition_sha256": COMPOSITION_PIN, "assertion_roster_sha256": tagged(roster_path), "denominators": COUNTS,
            "rows": rows, "separate_variant_count": len(extra), "frozen_row_counts": dict(Counter(row["family"] for row in rows.values())),
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--oracle", type=Path)
    cli.add_argument("--repaired", type=Path)
    cli.add_argument("--negative-history", nargs=4, type=Path, metavar=("POSITIVE_PLAN", "NEGATIVE_PLAN", "NOP", "UNTOUCHED"))
    args = cli.parse_args()
    negative_paths = [path.resolve() for path in args.negative_history] if args.negative_history else None
    write(args.output.resolve(), build(args.oracle.resolve() if args.oracle else None, args.repaired.resolve() if args.repaired else None, negative_paths))


if __name__ == "__main__":
    main()
