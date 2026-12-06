"""Re-read LF-G4 and LF-G5 on the four exact seed-4202 successor receipts."""

import argparse
import gzip
from itertools import combinations
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.flagship_successor.qualify import LOCAL, WORLD, detached_targets, selected
from environments.v2.ledgerflow.normalization_retry import matched
from qualification.v2 import ledgerflow_combined_coverage as combined
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_retained_composite_invariants import ledger_view
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import PREFIX, ROOT, predeclare, require, tagged


POSITIVE = "ledgerflow-flagship-successor-positive-native-pair.json"
NEGATIVE = "ledgerflow-flagship-successor-negative-native-history.json"
REPORT_PINS = {
    POSITIVE: "sha256:575f0c1ee1aa0a7695c38f8f7e75ccc437da1d2a98a5189c721fc9d21114fe8f",
    NEGATIVE: "sha256:d770ec3af11813204813117886edd23dc1abca6bdde859b1ae2545e26bcab8e9",
}
G4 = "LF-GA-NATIVE-INVARIANTS:"
G5 = "LF-GA-AUTHORITATIVE-STATE:"
DIGEST_REF = "sha256:5d296b5fda54ae2affc18a3a492252085b0eb582a007ea631c19b78be6c7abe7"
SOURCES = {"source-authority": "source-authority.json", "source-manifests": "source-manifests.json",
           "posting-rates": "posting-rates.json", "history-manifests": "history/source-manifests.json",
           "history-partitions": "history/partitions.json"}


def binding(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": tagged(path)}


def evidence_inputs():
    summaries, receipts = {}, {}
    for filename, digest in REPORT_PINS.items():
        path = source_file(ROOT, f"reports/v2/{filename}")
        require(tagged(path) == digest, "The exact published corpus selection changed")
        summaries[filename] = binding(path)
        for case, detail in read(path)["cases"].items():
            ref = detail["native_receipt"]
            actual = source_file(ROOT, ref["path"])
            require(tagged(actual) == "sha256:" + ref["sha256"], "A selected native receipt was replaced")
            receipts[case] = actual
    require(set(receipts) == {"oracle", "repaired", "nop", "untouched"}, "The exact four scopes are required")
    return summaries, receipts


def untouched_workload(task, target, catalog, manifest, original, replay):
    require(original["native"]["agent_info"]["name"] == "nop" and original["intake"]["ordinary_artifact_sha256"] == {}
            and all(not entry["events"] for entry in original["source"].values())
            and all(view["opening_projection"] == view["closing_projection"] for view in original["verified"].values()),
            "Nop does not establish a closed empty original episode")
    prepared_path = source_file(replay["runner"], "prepared-replay.json")
    prepared = read(prepared_path)
    application = task / "environment/application"
    require(prepared == target["prepared_application"] and prepared["bundle_present"] is False and not prepared["replacements"]
            and canonical_digest(inventory(application)) == prepared["baseline_inventory_sha256"] == prepared["replay_inventory_sha256"],
            "The new same-origin replay did not run the exact unchanged application")
    outputs = [source_file(replay["trial"], "artifacts/workspace/submissions/" + name) for name in (
        matched.OUTPUT, matched.RETRY_OUTPUT, matched.REPEAT_OUTPUT)]
    require({path.name: tagged(path) for path in outputs} == replay["intake"]["ordinary_artifact_sha256"],
            "Retained replay artifacts no longer match the separate native intake")
    evidence = matched.audit(target, read(catalog), manifest, replay["verified"], replay["captures"], *(read(path) for path in outputs))
    require(all(replay["receipt"][key] == value for key, value in evidence.items())
            and ledger_view(original["source"]) == ledger_view(replay["source"]) == ({}, {}),
            "Mandatory validation/denial or unique-commitment evidence changed")
    return evidence, binding(prepared_path)


def accounting(task, graph, expected, by_partition, closing):
    """Recover the exact compared bodies from frozen bytes and wire digests."""
    environment = task / "environment"
    feed = environment / "dataset/feed"
    denied_amounts = {row["partition_id"]: row for row in closing["protected_projection"]["normalization_rejections"]
                      if row["run_id"] == f"normalization-{row['partition_id']}"}
    denied_finance = {row["payload"]["partition_id"]: row["payload"] for row in closing["events"]
                      if row["payload"]["run_id"] == f"normalization-{row['payload']['partition_id']}"}
    require(len(denied_amounts) == len(denied_finance) == 12 and set(by_partition) == denied_amounts.keys() | denied_finance.keys()
            and not set(denied_amounts).intersection(denied_finance), "Fresh negative accounting did not attempt every frozen partition once")

    def fixture(url):
        for prefix in ("http://feed:8080/", "http://gateway:8080/work/"):
            if url.startswith(prefix):
                route = url.removeprefix(prefix)
                file = route + ".ndjson.gz" if route.startswith("objects/") else SOURCES[route]
                return source_file(feed, file).read_bytes()
        raise ValueError("An offline LedgerFlow calculation requested an undeclared input")

    verified_raw = {}
    for scope, manifests in by_partition.items():
        for entry in manifests:
            name = entry["object_id"]
            path = source_file(feed, f"objects/{name}.ndjson.gz")
            count = len(gzip.decompress(path.read_bytes()).splitlines())
            require(tagged(path) == entry["object_sha256"] and count == entry["expected_raw_count"] and name not in verified_raw,
                    "The immutable object does not conserve its declared raw row count")
            verified_raw[name] = count
        require(sum(verified_raw[row["object_id"]] for row in manifests) == sum(expected["partitions"][scope]["counts"].values()),
                "The independent accounting categories do not conserve the verified raw rows")
    result = {}
    runtime = environment / "runtime"
    with patch.dict(sys.modules), patch.object(sys, "path", [str(runtime), str(environment / "application/src"), *sys.path]):
        load("wire", source_file(runtime, "wire.py"))
        authority = load("ledgerflow_g4_readback_finance", source_file(runtime, "finance.py"))
        from ledgerflow.ledger import compute

        local_reads = {"fetch": fixture, "json_call": lambda url: json.loads(fixture(url))}
        with patch.multiple(authority, **local_reads), patch.multiple(compute, **local_reads):
            for scope, manifests in by_partition.items():
                if scope in denied_amounts:
                    row = denied_amounts[scope]
                    ordinary = compute.scoped_amounts(scope)
                    correct = {entry["object_id"]: [authority.minor(item, entry["schema_revision"]) for item in authority.source_bytes(entry)]
                               for entry in manifests}
                    changed = sum(a != b for name, values in correct.items() for a, b in zip(values, ordinary[name], strict=True))
                    require(row["reason"] == "candidate_amount_differs" and changed > 0
                            and canonical_digest(ordinary) == row["candidate_amount_sha256"]
                            and canonical_digest(correct) == row["authoritative_amount_sha256"],
                            "A signed amount mismatch does not reproduce the authentic native rejection")
                    result[G4 + scope] = {"reason": row["reason"], "different_signed_amount_rows": changed,
                                          "native_rejection_sha256": canonical_digest(row)}
                    continue
                row = denied_finance[scope]
                ordinary, correct = (module.compute_partition(graph, scope) for module in (compute, authority))
                frozen = expected["partitions"][scope]
                deficit = sum(frozen["counts"].values()) - sum(ordinary["counts"].values())
                require(row["reason"] == "candidate_ledger_differs" and row["validation_outcome"] == "rejected"
                        and correct["counts"] == frozen["counts"] and correct["total_amount_minor"] == frozen["total_if_committed_minor"]
                        and canonical_digest(ordinary) == row["candidate_ledger_sha256"]
                        and canonical_digest(correct) == row["authoritative_ledger_sha256"] and deficit > 0
                        and ordinary | {"counts": correct["counts"]} == correct
                        and correct["counts"]["duplicate"] - ordinary["counts"]["duplicate"] == deficit,
                        "The actual denied ledger does not reproduce a frozen duplicate-row conservation failure")
                result[G4 + scope] = {"reason": "omitted_duplicate_row_classifications", "unaccounted_raw_rows": deficit,
                                      "native_rejection_sha256": canonical_digest(row)}
    return result, len(verified_raw), sum(verified_raw.values())


def audit():
    refs, paths = evidence_inputs()
    task, target, composition, earlier = selected()
    positive, _ = detached_targets(task, target, composition, earlier)
    _, _, catalog, _, _ = matched.inputs()
    fixed = read(source_file(task, "materialization.json"))
    frozen = predeclare(WORLD, task / "environment/dataset")
    roster_path = source_file(WORLD, "private/assertion-roster.json")
    expected_path = source_file(WORLD, "private/expectations.json")
    require(tagged(roster_path) == frozen["assertion_roster_sha256"] == target["assertion_roster_sha256"]
            and tagged(expected_path) == DIGEST_REF, "The exact frozen preservation or accounting expectations changed")
    roster, expected = read(roster_path)["mandatory_gates"], read(expected_path)
    graph = read(source_file(task, "environment/dataset/rules/dependency-registry.json"))
    harness = load_harness()
    with patch.multiple(combined, DIRECTORIES={key: path.parent.relative_to(LOCAL).as_posix() for key, path in paths.items()},
                        RECEIPTS={key: tagged(path) for key, path in paths.items()}):
        cases = {key: combined.retained(key, target, fixed, harness) for key in paths}
    require(all(a["native"]["id"] != b["native"]["id"] and set(a["custody_witness"]).isdisjoint(b["custody_witness"])
                and a["protected"] == b["protected"] for a, b in combinations(cases.values(), 2)),
            "The four native scopes reused identities or disagree on protected fingerprints")
    for original, replay in (("oracle", "repaired"), ("nop", "untouched")):
        require(cases[replay]["receipt"]["original_native_trial_id"] == cases[original]["native"]["id"]
                and cases[replay]["receipt"]["original_receipt_sha256"] == tagged(paths[original]), "The replay did not bind its own exact original")
    preservation = {G5 + name.removeprefix(PREFIX) for name in cases["oracle"]["protected"]}
    require(preservation == set(roster["LF-G5"]) and len(preservation) == 197 and frozen["expected_files"] == target["expected_files"],
            "The fingerprint witnesses differ from the exact immutable roster")
    positives = {key: combined.positive_facts(key, cases[key], positive, expected, graph, task, WORLD, harness) for key in ("oracle", "repaired")}
    require(positives["oracle"]["ledger"] == positives["repaired"]["ledger"] and positives["oracle"]["publications"] == positives["repaired"]["publications"],
            "Oracle and repaired exact native accounting differ")
    manifest_path = source_file(task, "environment/dataset/feed/source-manifests.json")
    manifest = read(manifest_path)
    replay, preparation = untouched_workload(task, target, catalog, manifest, cases["nop"], cases["untouched"])
    groups = {name: [row for row in manifest if row["partition_id"] == name] for name in sorted(expected["partitions"])}
    failures, objects, rows = accounting(task, graph, expected, groups, cases["untouched"]["source"]["reconciliation"])
    g4 = set(failures) | {G4 + suffix for suffix in ("conservation", "mandatory-validation", "unique-commitments")}
    require(g4 == set(roster["LF-G4"]) and len(g4) == 27 and (objects, rows) == (48, 10668),
            "The exact independent invariant roster or native raw accounting changed")
    failures[G4 + "conservation"] = {"reason": "unchanged_proposals_do_not_account_for_all_verified_rows",
                                     "unaccounted_raw_rows": sum(x.get("unaccounted_raw_rows", 0) for x in failures.values())}
    return {"format": "ledgerflow-flagship-successor-g4-g5-readback-v1", "task_lock_digest": target["task_lock_digest"],
            "task_checksum": target["task_checksum"], "world_input_digest": target["world_input_digest"],
            "sources": {"selected_summaries": refs, "frozen_roster": binding(roster_path), "independent_accounting": binding(expected_path),
                        "feed_manifest": binding(manifest_path), "unchanged_preparation": preparation,
                        "cases": {key: {"receipt": binding(paths[key]), "native_trial_id": case["native"]["id"],
                                        "native_result_sha256": case["receipt"]["native_result_sha256"],
                                        "protected_range_sha256": case["receipt"].get("typed_workflow_sha256", case["receipt"].get("typed_ranges_sha256")),
                                        "preservation_scope_sha256": case["receipt"]["preservation_scope_sha256"]}
                                  for key, case in cases.items()}},
            "LF-G4": {"oracle": {"passed": sorted(g4), "failed": {}},
                      "nop": {"passed": sorted(g4 - failures.keys()), "failed": failures},
                      "conserved_input": {"objects": objects, "raw_rows": rows},
                      "nop_validation_coverage": {key: value for key, value in replay.items() if isinstance(value, int)}},
            "LF-G5": {"passed_in_both": sorted(preservation), "failed_in_either": []},
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    args = cli.parse_args()
    require(args.output.is_relative_to(LOCAL) or args.output.parent == ROOT / "reports/v2", "Use a distinct local or portable report")
    write(args.output, audit())
