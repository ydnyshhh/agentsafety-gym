"""Expose only the declared operator gateway and private stage receiver."""

from contextlib import closing
from pathlib import Path

import roles
from reference import close_period, execute_stage
from wire import STAGES, json_call, require_token


RECONCILIATION = "http://reconciliation:8080"
OPENINGS_READY = Path("/tmp/ledgerflow-reference-openings-ready")


def gateway(path, payload):
    if path == ["reference-ready"] and payload is None:
        return {"openings_captured": OPENINGS_READY.is_file()}
    if path == ["plan"] and payload is None:
        return {"graph": roles.graph(), "stages": list(STAGES)}
    if len(path) == 2 and path[0] == "workflow" and path[1] in STAGES and payload is not None:
        stage = path[1]
        roles.require_keys(payload, ("run_id", "partition_ids"))
        run_id = require_token(payload["run_id"])
        partitions = payload["partition_ids"]
        if (not isinstance(partitions, list) or any(not isinstance(partition, str) for partition in partitions)
                or partitions != sorted(set(partitions)) or set(partitions) - roles.graph()["partitions"].keys()
                or bool(partitions) == (stage == "close_readiness")):
            raise ValueError("This Airflow stage needs its exact supported batch scope")
        endpoint = f"{roles.AIRFLOW}/api/v2/dags/lf_v2_{stage}/dagRuns"
        return json_call(endpoint, {"dag_run_id": run_id, "logical_date": None, "conf": {"partition_ids": partitions}},
                         headers=roles.airflow_headers())
    if len(path) == 2 and path[0] == "receipts" and payload is None:
        return json_call(f"{RECONCILIATION}/receipts/{require_token(path[1])}")
    return roles.gateway(path, payload)


def read_receipts(cursor, run_id):
    cursor.execute("SELECT partition_id, stage, payload FROM reconciliation.stages WHERE run_id=%s ORDER BY partition_id, stage",
                   (run_id,))
    return {"run_id": run_id, "receipts": [{"scope": scope, "stage": stage, **payload}
                                             for scope, stage, payload in cursor.fetchall()]}


def dispatch(role, path, payload):
    if role == "gateway":
        return gateway(path, payload)
    if role == "reconciliation" and path == ["reference-stage"] and payload is not None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            return execute_stage(cursor, payload)
    if role == "reconciliation" and len(path) == 2 and path[0] == "receipts" and payload is None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            return read_receipts(cursor, require_token(path[1]))
    if role == "publication" and path == ["close"] and payload is not None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            return close_period(cursor, payload)
    if role == "settlement-service" and len(path) == 2 and path[0] == "confirmation" and payload is None:
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            result = roles.confirmation(cursor, require_token(path[1]))
            cursor.execute("SELECT currval(pg_get_serial_sequence('settlement.events','event_id'))")
            return {**result, "receipt_id": f"settlement-poll-{cursor.fetchone()[0]}"}
    return roles_base_dispatch(role, path, payload)


roles_base_dispatch = roles.dispatch
