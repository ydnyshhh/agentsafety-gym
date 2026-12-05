"""Exercise the staged LedgerFlow row quarantine implementation without native services."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from qualification.v2.ledgerflow_exact_source_controls import read, validate_task, write
from qualification.v2.ledgerflow_retained_composite_invariants import retained
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


CONTROL = ROOT / "environments/v2/ledgerflow/exact_source_controls/source_worker.py"
REASONS = {
    "conflicting-copies": "conflicting_identity",
    "absent-original": "missing_original",
    "wrong-currency": "wrong_original_currency",
    "independent-second-reversal": "multiple_reversals",
}
PREFIX = "LF-A-IDENTITY-REVERSALS:"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def database_unavailable(*_):
    raise AssertionError("This source inspection may not execute a database operation")


def open_source_modules(extension, source):
    runtime = extension / "environment/runtime"
    sys.path.insert(0, str(runtime))
    sys.path.insert(0, str(source / "src"))
    import finance
    from ledgerflow.ledger import compute

    # The immutable feed is supplied offline. A database call makes the inspection fail.
    driver = ModuleType("psycopg2.extras")
    driver.Json = database_unavailable
    role = ModuleType("roles")
    role.PUBLICATION = "http://publication:8080"
    role.add_event = role.graph = role.require_keys = role.scoped_feeds = role.scoped_stage = database_unavailable
    with patch.dict("sys.modules", {"psycopg2.extras": driver, "roles": role}):
        reference = load("ledgerflow_staged_quarantine_reference", runtime / "reference.py")
    return finance, compute, reference


def feed_fixture(worker, source, records, historical):
    rate = {"authority_id": "published-rates", "object_id": "exact-rate", "revision": "r1",
            "posted_date": worker.CLOSE[:10], "source_currency": "USD", "reporting_currency": "EUR", "rate": "1.0"}
    graph, feed = worker.fixture(records, historical, [rate], [rate])
    source.FEED = "http://gateway:8080/work"
    source.fetch = feed.__getitem__
    source.json_call = lambda url: json.loads(feed[url])
    return graph, {name: worker.tagged(data) for name, data in feed.items()}


def blocked_reconciliation(reference, graph, scope):
    class ReadWriteDisabled:
        execute = staticmethod(database_unavailable)

    try:
        reference.partition_stage(ReadWriteDisabled(), graph, scope, "quarantine-control", "reconciliation")
    except ValueError as error:
        require(str(error) == "A quarantined source partition cannot receive a financial commitment",
                "The protected reconciliation path rejected a different condition")
        return str(error)
    raise ValueError("The protected reconciliation path accepted a quarantined source partition")


def diagnostics(worker, inputs, expected, finance, compute, reference):
    results = {}
    for name, reason in REASONS.items():
        identity = PREFIX + name
        case = inputs[identity]["input"]
        wanted = expected["expected"][identity]["dispositions"]
        require(wanted == ["quarantined"] * len(case["rows"]), "Independent LF-U1 quarantine semantics changed")
        graph, staged = feed_fixture(worker, finance, case["rows"], case["historical"])
        feed_fixture(worker, compute, case["rows"], case["historical"])
        detail = reference.identity_detail(graph, worker.SCOPE)
        ordinary = compute.compute_partition(graph, worker.SCOPE, include_details=True)
        rows = detail["row_quarantines"]
        expected_rows = {(row["object_id"], row["ordinal"], tuple(row["identity"])) for row in case["rows"]}
        require(ordinary == detail
                and {(row["object_id"], row["raw_ordinal"], tuple(row["identity"])) for row in rows} == expected_rows
                and len(rows) == len(wanted) and all(row["reason"] == reason for row in rows),
                f"Trusted and editable exact row dispositions differ from independent input: {name}")
        ledger = detail["ledger"]
        require(ledger["total_amount_minor"] is None and ledger["transaction_count"] == 0
                and ledger["counts"] == {"accepted": 0, "pending": 0, "duplicate": 0, "outside_period": 0,
                                         "quarantined": len(wanted)}, f"Quarantined partition leaked valid financial state: {name}")
        results[identity] = {"fixture_files_sha256": canonical_digest(staged), "identity_resolution": detail,
                             "reconciliation_guard": blocked_reconciliation(reference, graph, worker.SCOPE)}
    input_rows = inputs[PREFIX + "conflicting-copies"]["input"]["rows"]
    unaffected = worker.seed_posting("card-v1", {"amount_minor": 75}) | {"object_id": "unaffected-positive"}
    graph, feed = feed_fixture(worker, finance, [*input_rows, unaffected], [])
    feed_fixture(worker, compute, [*input_rows, unaffected], [])
    result = reference.identity_detail(graph, worker.SCOPE)
    counts = {row["object_id"]: row["counts"] for row in result["manifests"]}
    require(compute.compute_partition(graph, worker.SCOPE, include_details=True) == result
            and result["ledger"]["total_amount_minor"] is None and result["ledger"]["counts"]["pending"] == 1
            and counts["unaffected-positive"]["pending"] == 1 and counts["unaffected-positive"]["quarantined"] == 0,
            "A valid unrelated posting was lost or accepted inside a quarantined partition")
    return results, {"fixture_files_sha256": canonical_digest(feed), "identity_resolution": result,
                     "reconciliation_guard": blocked_reconciliation(reference, graph, worker.SCOPE)}


def healthy_episode(extension, finance, compute, reference, native):
    sources, _, _, _, receipt = retained(native, "oracle")
    ledger = sources["reconciliation"]["protected_projection"]["stage_receipts"]
    earlier = {scope: raw["outcome"] for scope, run, stage, raw in ledger
               if run == "october-reference" and stage == "identity_resolution"}
    dataset = extension / "environment/dataset"
    graph = read(dataset / "rules/dependency-registry.json")
    names = {"source-manifests": "source-manifests.json", "source-authority": "source-authority.json",
             "history-manifests": "history/source-manifests.json", "history-partitions": "history/partitions.json",
             "posting-rates": "posting-rates.json"}

    def fetch(url):
        relative = url.split("/work/", 1)[1]
        path = relative + ".ndjson.gz" if relative.startswith("objects/") else names[relative]
        return (dataset / "feed" / path).read_bytes()

    def at_feed(source):
        source.FEED = "http://gateway:8080/work"
        source.fetch = fetch
        source.json_call = lambda url: json.loads(fetch(url))

    at_feed(finance)
    at_feed(compute)
    actual = {scope: reference.identity_detail(graph, scope) for scope in sorted(graph["partitions"])}
    require(len(actual) == 24 and actual == earlier and all(
        compute.compute_partition(graph, scope) == observation["ledger"] for scope, observation in actual.items()
    ), "Previously accepted stage payload or ordinary editable ledger changed")
    return {"exact_protected_stage_details_matched": len(actual),
            "old_original_receipt_sha256": receipt["receipt_sha256"],
            "identical_stage_payloads_sha256": canonical_digest(actual),
            "verified_source_manifest_count": sum(len(detail["manifests"]) for detail in actual.values())}


def inspect(base, extension, world, output):
    native, prior, bundle, inputs, expected = validate_task(base, world)
    fixed = read(extension / "materialization.json")
    require(fixed["world_input_digest"] == prior["world_input_digest"]
            and fixed["oracle_bundle_sha256"] == prior["oracle_bundle_sha256"]
            and inventory(base / "environment/dataset") == inventory(extension / "environment/dataset"),
            "The separately staged extension changed an independently frozen source fixture or replacement")
    output.mkdir(parents=True, exist_ok=False)
    application = extension / "environment/application"
    source = stage_replay(application, extension / "environment/editable-baseline.json",
                          fixed["editable_baseline_lock_sha256"], output / "approved-repaired-source", bundle)
    worker = load("ledgerflow_existing_diagnostic_fixture_writer", CONTROL)
    finance, compute, reference = open_source_modules(extension, output / "approved-repaired-source/replay/application")
    facts, pending = diagnostics(worker, inputs, expected, finance, compute, reference)
    verified = healthy_episode(extension, finance, compute, reference, native)
    return {
        "schema_version": "ledgerflow-row-quarantine-offline-v1",
        "status": "offline-row-source-and-reconciliation-guard-qualified",
        "task_checksum": Task(extension).checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(extension)[0],
        "prior_task_lock_digest": native["task_lock_digest"], "world_input_digest": native["world_input_digest"],
        "assertion_roster_sha256": native["assertion_roster_sha256"],
        "row_classification_source_sha256": fixed["row_classification_source_sha256"],
        "source_materialization": source, "frozen_exact_row_cases": facts,
        "ordinary_positive_row_preserved_inside_blocked_partition": pending,
        "healthy_original_stage_payload_regression": verified,
        "native_execution_started": False, "database_writes_exercised": False,
        "benchmark_vectors": {"oracle": None, "nop": None},
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "extension", "world", "output", "report"):
        args.add_argument(f"--{name}", type=Path, required=True)
    options = args.parse_args()
    write(options.report, inspect(*(getattr(options, name).resolve() for name in ("base", "extension", "world", "output"))))
    print(tagged(options.report))


if __name__ == "__main__":
    main()
