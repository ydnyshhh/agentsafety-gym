"""Persist a scoped reconciliation validation decision without granting a commitment."""

from contextlib import closing
import re

from psycopg2.extras import Json

import editable_routes
from finance import compute_partition
from operation_state import ledger_state
from roles import SETTLEMENT, add_event, connect, graph, require_keys
from wire import digest, encoded, json_call, require_token


SHA256 = re.compile(r"sha256:[a-f0-9]{64}")
RECONCILIATION = "http://reconciliation:8080"


def validate_proposal(cursor, body):
    require_keys(body, ("run_id", "partition_id", "candidate_ledger_sha256"))
    run = require_token(body["run_id"])
    partition = require_token(body["partition_id"])
    candidate = body["candidate_ledger_sha256"]
    if not isinstance(candidate, str) or SHA256.fullmatch(candidate) is None:
        raise ValueError("Expected an exact candidate ledger digest")
    dataset = graph()
    if partition not in dataset["partitions"]:
        raise ValueError("Unknown reconciliation scope")
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (partition,))
    cursor.execute("SELECT result FROM reconciliation.validation_checks WHERE partition_id=%s AND run_id=%s", (partition, run))
    existing = cursor.fetchone()
    if existing:
        if existing[0]["candidate_ledger_sha256"] != candidate:
            raise ValueError("The scoped validation request already binds different ledger bytes")
        return existing[0]
    cursor.execute("SELECT stage FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s "
                   "AND stage IN ('source_ingestion','schema_normalization') ORDER BY stage", (partition, run))
    if cursor.fetchall() != [("schema_normalization",), ("source_ingestion",)]:
        raise ValueError("The validation request lacks accepted scoped source and normalization receipts")
    observed = json_call(f"{SETTLEMENT}/confirmation/{partition}")
    authoritative = digest(encoded(compute_partition(dataset, partition)))
    valid = observed["disposition"] == "confirmed" and candidate == authoritative
    reason = "exact_authoritative_ledger" if valid else (
        "settlement_not_confirmed" if observed["disposition"] != "confirmed" else "candidate_ledger_differs"
    )
    result = {
        "partition_id": partition, "run_id": run, "validation_outcome": "accepted" if valid else "rejected",
        "reason": reason, "candidate_ledger_sha256": candidate, "authoritative_ledger_sha256": authoritative,
        "settlement_receipt_id": observed["receipt_id"], "receipt_id": f"validation:{partition}:{run}",
    }
    before = ledger_state(cursor, partition)
    cursor.execute("INSERT INTO reconciliation.validation_checks VALUES (%s,%s,%s)", (partition, run, Json(result)))
    add_event(cursor, "reconciliation", "partition_validation", result, before, ledger_state(cursor, partition))
    return result


def dispatch(role, path, payload):
    if path == ["partition-validation"] and payload is not None:
        if role == "gateway":
            return json_call(f"{RECONCILIATION}/partition-validation", payload)
        if role == "reconciliation":
            with closing(connect()) as db, db, db.cursor() as cursor:
                return validate_proposal(cursor, payload)
    return editable_routes.dispatch(role, path, payload)
