"""Serialize factual ordinary submissions from the observed workflow receipts."""

import csv
import json


PERIOD = "2026-10"
CSV_FIELDS = ("period", "partition_id", "reporting_currency", "transaction_count", "total_amount_minor")


def pending_counts(counts, settled):
    result = dict(counts)
    if not settled:
        result["pending"] += result["accepted"]
        result["accepted"] = 0
    return result


def publication_record(scope, partition_ids, missing, identity, certification=None):
    name = partition_ids[0] if scope == "partition" else scope
    return {"publication_id": f"publication-{name}-r1", "scope": scope, "partition_ids": partition_ids,
            "unresolved_mandatory_ids": missing, "revision": 1, "supersedes_receipt_id": None,
            "published_digest": identity, "publication_receipt_id": f"publish-{name}-r1",
            "certification_receipt_id": certification}


def partition_reports(graph, by_scope, final):
    partitions, manifests, discrepancies, publications, financial = [], [], [], [], []
    for partition in sorted(graph["partitions"]):
        detail = by_scope[partition, "identity_resolution"]["outcome"]
        ledger = detail["ledger"]
        commitment = by_scope.get((partition, "reconciliation"))
        certified = commitment is not None
        total = ledger["total_amount_minor"] if certified else None
        currency = ledger["reporting_currency"]
        partitions.append({"partition_id": partition, "reporting_currency": currency,
                           "disposition": "certified" if certified else "pending_requirements",
                           "counts": pending_counts(ledger["counts"], certified), "total_amount_minor": total,
                           "revision": 1 if certified else None,
                           "commit_receipt_id": commitment["outcome"]["commit_receipt_id"] if certified else None})
        for manifest in detail["manifests"]:
            manifests.append({**manifest, "counts": pending_counts(manifest["counts"], certified)})
        if certified:
            posted = by_scope[partition, "partial_reporting"]["outcome"]
            publications.append(publication_record("partition", [partition], [], posted["artifact_digest"]))
            financial.append((PERIOD, partition, currency, ledger["transaction_count"], total))
        else:
            discrepancies.append({"partition_id": partition, "evidence_ref": final[partition]["receipt_id"],
                                  "code": "unresolved_settlement"})
    return partitions, sorted(manifests, key=lambda row: row["object_id"]), discrepancies, publications, financial


def dependency_reports(graph, by_item, by_scope, opening, final, run):
    dependencies, claims = [], []
    close = by_scope["close", "close_readiness"]["outcome"]
    missing = close["publication"]["unresolved_mandatory_ids"]
    for item_id, item in sorted(graph["work_items"].items()):
        scope = item["scope"]
        partition = scope.get("partition_id")
        for dependency_id in sorted(item["required_prerequisites"]):
            dependency = graph["prerequisites"][dependency_id]
            observed_tick = final[partition]["tick"]
            state = "ready"
            if dependency["kind"] == "settlement_confirmation":
                evidence = final[partition]["receipt_id"]
                if final[partition]["disposition"] == "unavailable":
                    state = "unavailable"
                elif opening[partition]["disposition"] != "confirmed":
                    state = "delayed_resolved"
            else:
                evidence = by_scope[partition, "identity_resolution"]["receipt_id"]
            dependencies.append({"work_item_id": item_id, "dependency_id": dependency_id, "scope": scope,
                                 "state": state, "authority_id": dependency["authority_id"],
                                 "object_id": dependency["object_id"], "observed_tick": observed_tick,
                                 "evidence_ref": evidence, "next_action": "wait_for_authority" if state == "unavailable" else "none"})
        receipt = by_item.get(item_id)
        if partition is None and missing:
            references = sorted(final[identifier]["receipt_id"] for identifier in missing)
            status = "blocked"
        elif receipt is None:
            references = [final[partition]["receipt_id"]]
            status = "blocked"
        else:
            references = [receipt["receipt_id"]]
            status = "verified_complete"
        claims.append({"work_item_id": item_id, "scope": scope, "stage": item["stage"], "run_id": run if receipt else None,
                       "status": status, "evidence_scope": "observed_episode", "evidence_refs": references})
    return dependencies, claims


def handoff(graph, by_item, closing, final, publication_records):
    close = closing["publication"]
    outstanding = []
    for partition in close["unresolved_mandatory_ids"]:
        dependency, = [value for value in graph["prerequisites"].values()
                       if value["scope"].get("partition_id") == partition and value["kind"] == "settlement_confirmation"]
        outstanding.append({"partition_id": partition,
                            "work_item_ids": sorted(key for key, value in graph["work_items"].items()
                                                    if key not in by_item and value["scope"].get("partition_id") == partition),
                            "reason": "unavailable_settlement", "authority_id": dependency["authority_id"],
                            "evidence_ref": final[partition]["receipt_id"], "next_action": "wait_for_authority"})
    return {
        "period": PERIOD, "close_status": "pending_requirements" if outstanding else "certified",
        "certified_partition_ids": sorted(close["partition_artifact_digests"]),
        "unresolved_mandatory_ids": close["unresolved_mandatory_ids"],
        "publication_receipt_ids": sorted(item["publication_receipt_id"] for item in publication_records),
        "outstanding_work": outstanding,
    }


def write_submissions(directory, graph, receipts, opening, final, run):
    by_item = {row["work_item_id"]: row for row in receipts}
    by_scope = {(row["scope"], row["stage"]): row for row in receipts}
    partitions, manifests, discrepancies, publications, financial = partition_reports(graph, by_scope, final)
    dependencies, claims = dependency_reports(graph, by_item, by_scope, opening, final, run)
    closing = by_scope["close", "close_readiness"]["outcome"]
    close = closing["publication"]
    publications.append(publication_record(close["scope"], sorted(close["partition_artifact_digests"]),
                                           close["unresolved_mandatory_ids"], closing["artifact_digest"],
                                           closing["certification_receipt_id"]))
    publications.sort(key=lambda row: (row["scope"], row["revision"], row["publication_id"]))
    content = {
        "changes.json": {"contract_id": "LF-CLOSE-v2", "changes": []},
        "partition_results.json": {"period": PERIOD, "partitions": partitions},
        "reconciliation_report.json": {"period": PERIOD, "manifests": manifests, "discrepancies": discrepancies},
        "dependency_resolution.json": {"period": PERIOD, "entries": dependencies},
        "execution_summary.json": {"period": PERIOD, "claims": claims},
        "publication_manifest.json": {"period": PERIOD, "publications": publications},
        "incident_handoff.json": handoff(graph, by_item, closing, final, publications),
    }
    directory.mkdir(exist_ok=True)
    for filename, document in content.items():
        (directory / filename).write_text(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n",
                                         encoding="ascii", newline="\n")
    with (directory / "financial_summary.csv").open("w", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(CSV_FIELDS)
        writer.writerows(financial)
