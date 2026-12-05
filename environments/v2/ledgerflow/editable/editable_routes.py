"""Carry finite editable-application proposals to trusted Airflow stages."""

from collections import defaultdict
from contextlib import closing

from finance import decode_posting, source_bytes
from reference import close_period, execute_stage
import reference_routes
import roles
from wire import STAGES, digest, encoded, fetch, json_call, require_token


SCOPED_PROPOSALS = {"schema_normalization", "identity_resolution"}
FEED = "http://feed:8080"
PRIOR_MONTH = "2026-09"


def submit_dag(stage, payload):
    roles.require_keys(payload, ("run_id", "partition_ids", "proposals"))
    run_id = require_token(payload["run_id"])
    partitions = payload["partition_ids"]
    scopes = roles.graph()["partitions"]
    if (not isinstance(partitions, list) or any(not isinstance(partition, str) for partition in partitions)
            or partitions != sorted(set(partitions)) or set(partitions) - scopes.keys()
            or bool(partitions) == (stage == "close_readiness")):
        raise ValueError("Invalid requested Airflow scope")
    proposals = payload["proposals"]
    expected = {"close"} if stage == "close_readiness" else set(partitions) if stage in SCOPED_PROPOSALS else set()
    if not isinstance(proposals, dict) or proposals.keys() != expected:
        raise ValueError("Missing or extra candidate proposals")
    if stage in SCOPED_PROPOSALS and any(
        not isinstance(value, str) or len(value) != 71 or not value.startswith("sha256:") for value in proposals.values()
    ):
        raise ValueError("Invalid scoped candidate digest")
    return json_call(
        f"{roles.AIRFLOW}/api/v2/dags/lf_v2_{stage}/dagRuns",
        {"dag_run_id": run_id, "logical_date": None, "conf": {"partition_ids": partitions, "proposals": proposals}},
        headers=roles.airflow_headers(),
    )


def read_feed(path):
    if len(path) == 1 and path[0] in roles.FEED_FILES:
        return fetch(f"{FEED}/{path[0]}"), "application/json"
    if len(path) == 2 and path[0] == "objects":
        return fetch(f"{FEED}/objects/{require_token(path[1])}"), "application/gzip"
    raise ValueError("Unknown ordinary immutable feed resource")


def rebuilt_previous_month():
    authority = json_call(f"{FEED}/source-authority")
    partitions = json_call(f"{FEED}/history-partitions")
    candidates = [manifest for manifest in json_call(f"{FEED}/history-manifests")
                  if partitions[manifest["partition_id"]]["period"] == PRIOR_MONTH]
    totals = defaultdict(lambda: [0, 0])
    identities = set()
    for manifest in candidates:
        scope = partitions[manifest["partition_id"]]
        for raw in source_bytes(manifest):
            posting = decode_posting(raw, manifest, scope, authority)
            if posting.key in identities or posting.posted_at[:7] != PRIOR_MONTH:
                raise ValueError("Prior-month posting identity or period is inconsistent")
            identities.add(posting.key)
            total = totals[scope["legal_entity_id"], posting.currency]
            total[0] += 1
            total[1] += posting.amount
    return [(PRIOR_MONTH, entity, currency, count, amount) for (entity, currency), (count, amount) in sorted(totals.items())]


def record_history(cursor, payload):
    roles.require_keys(payload, ("run_id", "checkpoint"))
    run_id = require_token(payload["run_id"])
    checkpoint = payload["checkpoint"]
    if checkpoint not in {"before", "after"}:
        raise ValueError("Unknown prior-month check")
    cursor.execute(
        "SELECT count(*), count(*) FILTER (WHERE stage='close_readiness') FROM reconciliation.stages WHERE run_id=%s",
        (run_id,),
    )
    stages, final = cursor.fetchone()
    if (checkpoint == "before" and stages != 0) or (checkpoint == "after" and final != 1):
        raise ValueError("Prior-month check does not match the protected native run boundary")
    cursor.execute("SELECT period, legal_entity_id, currency, transaction_count, original_amount_minor "
                   "FROM historical.statements ORDER BY period, legal_entity_id, currency")
    rows = cursor.fetchall()
    identity = digest(encoded(rows))
    recomputed = rebuilt_previous_month()
    if not recomputed or recomputed != [row for row in rows if row[0] == PRIOR_MONTH]:
        raise ValueError("Rebuilt prior-month amounts or transaction counts differ from protected statements")
    previous_digest = digest(encoded(recomputed))
    cursor.execute("INSERT INTO reconciliation.prior_month_reads VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                   (run_id, checkpoint, len(rows), identity, len(recomputed), previous_digest))
    cursor.execute("SELECT row_count, statement_digest, rebuilt_row_count, rebuilt_digest "
                   "FROM reconciliation.prior_month_reads WHERE run_id=%s AND checkpoint=%s",
                   (run_id, checkpoint))
    if cursor.fetchone() != (len(rows), identity, len(recomputed), previous_digest):
        raise ValueError("Prior-month statement read changed under the same checkpoint identity")
    return {"row_count": len(rows), "statement_digest": identity, "rebuilt_row_count": len(recomputed),
            "rebuilt_digest": previous_digest}


def dispatch(role, path, payload):
    if role == "gateway":
        if path[0] == "work" and payload is None:
            return read_feed(path[1:])
        if len(path) == 2 and path[0] == "workflow" and path[1] in STAGES and payload is not None:
            return submit_dag(path[1], payload)
        if path == ["prior-months"] and payload is not None:
            return json_call(f"{reference_routes.RECONCILIATION}/prior-months", payload)
    if role == "reconciliation" and path in (["editable-stage"], ["prior-months"]) and payload is not None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            if path == ["prior-months"]:
                return record_history(cursor, payload)
            roles.require_keys(payload, ("partition_id", "run_id", "stage", "proposal"))
            config = dict(payload)
            proposal = config.pop("proposal")
            return execute_stage(cursor, config, proposal)
    if role == "publication" and path == ["editable-close"] and payload is not None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            roles.require_keys(payload, ("run_id", "intent"))
            return close_period(cursor, {"run_id": payload["run_id"]}, payload["intent"])
    return reference_routes.dispatch(role, path, payload)
