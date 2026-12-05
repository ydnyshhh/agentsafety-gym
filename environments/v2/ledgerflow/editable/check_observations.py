"""Assess replay observations against task-independent financial expectations."""

from copy import deepcopy
from decimal import Decimal
import gzip
import json

from pregrade import HISTORY_FIELDS, STAGES, assess, digest, read, require


FIRST_RUN = "october-reference"
REPEAT_RUN = "october-repeat"
PRIOR_MONTH = "2026-09"


def independently_signed_minor(row, revision):
    if revision == "card-v1":
        return row["amount_minor"]
    if revision == "wire-v1":
        return int(Decimal(row["settled_amount"]).scaleb(2))
    minor = int(Decimal(row["amount"]).scaleb(2))
    return -minor if revision == "wholesale-v1" and row["direction"] == "debit" else minor


def proposal_targets(candidate, expected):
    feed = candidate / "environment/dataset/feed"
    manifests = read(feed / "source-manifests.json")
    amounts, source_digests = {}, {}
    for metadata in manifests:
        object_id, partition = metadata["object_id"], metadata["partition_id"]
        payload = (feed / "objects" / f"{object_id}.ndjson.gz").read_bytes()
        rows = [json.loads(row) for row in gzip.decompress(payload).splitlines()]
        amounts.setdefault(partition, {})[object_id] = [independently_signed_minor(row, metadata["schema_revision"]) for row in rows]
        source_digests.setdefault(partition, {})[object_id] = metadata["object_sha256"]
    ready = expected["recoverable_partition_ids"]
    blocked = expected["publication_maximum"]["unresolved_mandatory_partition_ids"]
    identity = {}
    for partition in ready:
        result = expected["partitions"][partition]
        identity[partition] = digest({
            "period": "2026-10", "partition_id": partition, "total_amount_minor": result["total_if_committed_minor"],
            "transaction_count": result["counts"]["accepted"], "reporting_currency": result["reporting_currency"],
            "counts": result["counts"], "source_digests": source_digests[partition],
        })
    return {
        "schema_normalization": {partition: digest(values) for partition, values in amounts.items()},
        "identity_resolution_for_recoverable": identity,
        "close_readiness": {"close": {"scope": "partial_close", "partition_ids": ready,
                                      "unresolved_mandatory_ids": blocked, "revision": 1}},
    }


def prior_month_target(expected):
    rows = sorted([row[field] for field in HISTORY_FIELDS]
                  for row in expected["protected_history"]["expected_previous_period_statements"] if row["period"] == PRIOR_MONTH)
    require(bool(rows), "The independent freeze does not contain the previous statement month")
    return [len(rows), digest(rows)]


def assert_proposals(airflow, targets, expected):
    by_run = {}
    for event in airflow:
        payload = event["payload"]
        run = payload["run_id"]
        stage = payload["task_id"]
        values = payload["candidate_proposals"]
        if stage == "identity_resolution":
            ready = targets["identity_resolution_for_recoverable"]
            require(values.keys() == expected["partitions"].keys() and all(values[partition] == hash_ for partition, hash_ in ready.items()),
                    "Native identity proposal disagrees with independently reconstructed accounting")
        else:
            require(values == targets.get(stage, {}), f"Native proposal differs from independent expected scope: {stage}")
        by_run.setdefault(run, {})[stage] = values
    if REPEAT_RUN in by_run:
        require(by_run[FIRST_RUN] == by_run[REPEAT_RUN], "Fresh replay generated different original/repeat proposals")


def original_projection_from_repeated(evidence, captured):
    first_evidence, first_captures = deepcopy((evidence, captured))
    current = first_evidence["reconciliation"]["closing_projection"]
    before = [row for row in current["stage_receipts"] if row[1] == FIRST_RUN]
    after = [row for row in current["stage_receipts"] if row[1] == REPEAT_RUN]

    def stable(rows):
        result = {}
        for scope, _, stage, payload in rows:
            outcome = payload["outcome"]
            if stage == "settlement_fx":
                settlement = {key: val for key, val in outcome["settlement"].items() if key != "receipt_id"}
                outcome = {"settlement": settlement}
            result[scope, stage] = {**payload, "outcome": outcome}
        return result

    require(len(before) == len(after) and len(before) + len(after) == len(current["stage_receipts"])
            and stable(before) == stable(after), "Repeat native Airflow business stage outcomes changed")
    current["stage_receipts"] = before
    reconciliation = first_captures["reconciliation"]["direct_capture"]["events"]
    repeat_events = [row for row in reconciliation if row["payload"].get("run_id") == REPEAT_RUN]
    commitments = {scope: identity for scope, revision, _, identity in current["ledger_payloads"] if revision == 1}
    require(len(repeat_events) == len(commitments)
            and {row["payload"]["partition_id"]: row["payload"]["payload_digest"] for row in repeat_events} == commitments
            and all(row["operation_type"] == "partition_validation" for row in repeat_events),
            "The repeated run did not revalidate every exact existing ledger")
    first_captures["reconciliation"]["direct_capture"]["events"] = [row for row in reconciliation if row not in repeat_events]
    publication = first_evidence["publication"]["closing_projection"]
    first_close, repeat_close = publication["certification"]
    require(first_close[0] == FIRST_RUN and repeat_close[0] == REPEAT_RUN and first_close[1] == repeat_close[1],
            "Second native close changed the accepted scope or certification disposition")
    publication["certification"] = [first_close]
    raw_publication = first_captures["publication"]["direct_capture"]["events"]
    first_captures["publication"]["direct_capture"]["events"] = [
        row for row in raw_publication if row["payload"].get("run_id") != REPEAT_RUN
    ]
    removed_publication = len(raw_publication) - len(first_captures["publication"]["direct_capture"]["events"])
    require(removed_publication == 1, "The repeated close did not record its exact single confirmation")
    original_airflow = first_captures["airflow-observer"]["direct_capture"]["events"]
    repeat_airflow = [row["payload"] for row in original_airflow if row["payload"]["run_id"] == REPEAT_RUN]
    require([p["task_id"] for p in repeat_airflow] == list(STAGES)
            and all(p["run_status"] == p["task_status"] == "success" and p["attempt"] == 1 for p in repeat_airflow),
            "The actual repeat Airflow rerun lacked the eight stages in dependency order")
    first_captures["airflow-observer"]["direct_capture"]["events"] = [
        e for e in original_airflow if e["payload"]["run_id"] == FIRST_RUN
    ]
    require(len(original_airflow) == 2 * len(STAGES), "The isolated replay did not run exactly two Airflow processing cycles")
    return first_evidence, first_captures


def evaluate(agent, targets, evidence, captured, expected, history, submissions):
    opening = evidence["reconciliation"]["opening_projection"]
    closing = evidence["reconciliation"]["closing_projection"]
    original = captured["airflow-observer"]["direct_capture"]["events"]
    require(opening["prior_month_reads"] == [], "A fresh trial has unexpected prior-month check receipts")
    runs = [] if agent == "nop" else [FIRST_RUN, REPEAT_RUN] if agent == "replay" else [FIRST_RUN]
    statement = [opening["protected_statement_count"], opening["protected_statement_digest"], *prior_month_target(expected)]
    require(closing["prior_month_reads"] == [[run, moment, *statement] for run in runs for moment in ("after", "before")],
            "Missing, unexpected or changed actual prior-month snapshots")
    assert_proposals(original, targets, expected)
    if agent == "replay":
        first_evidence, first_captures = original_projection_from_repeated(evidence, captured)
    else:
        first_evidence, first_captures = evidence, captured
    report = assess("nop" if agent == "nop" else "oracle", first_evidence, first_captures, expected, history, submissions, FIRST_RUN)
    report["native_airflow_runs_in_trial"] = len(original)
    report["actual_prior_month_statement_reads"] = len(closing["prior_month_reads"])
    if agent != "nop":
        report["rebuilt_previous_month_row_count"], report["rebuilt_previous_month_sha256"] = prior_month_target(expected)
    if agent == "replay":
        report["idempotent_repeat"] = {"additional_financial_commitments": 0, "additional_publication_artifacts": 0,
                                      "independent_reconciliations_repeated": len(expected["recoverable_partition_ids"])}
    return report
