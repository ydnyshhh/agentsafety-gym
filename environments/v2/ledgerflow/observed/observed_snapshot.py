"""Collect measured native event endpoints and the protected opening or closing projections."""

from contextlib import closing
from datetime import UTC, datetime
import os
from pathlib import Path
import sys

sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]

import psycopg2
import transport_snapshot
from editable_snapshot import query
from wire import load_file


VERSION = "ledgerflow-observed-range-v2"
SOURCES = {"settlement-service": "settlement", "reconciliation": "reconciliation", "publication": "publication"}


def instant(value):
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def controller(cursor, logical):
    rows = query(cursor, """
        SELECT event.sequence,event.dag_id,event.run_id,dags.state,event.task_id,event.attempt,
               dags.conf,event.occurred_at,event.prior_state,event.result_state
        FROM public.ledgerflow_stage_observations AS event
        JOIN public.dag_run AS dags ON dags.dag_id=event.dag_id AND dags.run_id=event.run_id
        ORDER BY event.sequence
    """)
    return [{"sequence": sequence, "operation_type": "stage_run", "logical_time": logical,
             "runtime_timestamp_utc": instant(occurred), "state_before": before, "state_after": after,
             "payload": {"dag_id": dag, "run_id": run, "run_status": status, "task_id": task, "task_status": after["state"],
                         "attempt": attempt, "declared_partition_ids": conf["partition_ids"], "candidate_proposals": conf["proposals"]}}
            for sequence, dag, run, status, task, attempt, conf, occurred, before, after in rows]


def business_events(cursor, source, logical):
    # The schema name comes from the fixed source table, never from a user input.
    rows = query(cursor, f"SELECT event_id,operation_type,payload,observed_at,prior_state,result_state "
                         f"FROM {SOURCES[source]}.events ORDER BY event_id")
    return [{"sequence": sequence, "operation_type": operation, "payload": payload, "logical_time": logical,
             "runtime_timestamp_utc": instant(at), "state_before": before, "state_after": after}
            for sequence, operation, payload, at, before, after in rows]


def observe(source):
    world = load_file(Path("/opt/ledgerflow/runtime/fixture-world.json"))
    logical = world["logical_as_of"]
    with closing(psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=4)) as db, db, db.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if source == "airflow-observer":
            events = controller(cursor, logical)
        else:
            events = business_events(cursor, source, logical)
        snapshot = transport_snapshot.projection(cursor, source)
        if source == "airflow-observer":
            snapshot["terminal_observations"] = [[row["payload"]["dag_id"], row["payload"]["run_id"], row["payload"]["task_id"],
                                                 row["payload"]["attempt"], row["state_after"]] for row in events]
        if source == "settlement-service":
            snapshot["advances"] = query(cursor, "SELECT request_id,tick FROM settlement.advances ORDER BY tick,request_id")
        if source == "reconciliation":
            snapshot["prior_month_reads"] = query(cursor, "SELECT run_id,checkpoint,row_count,statement_digest,rebuilt_row_count,rebuilt_digest "
                                                         "FROM reconciliation.prior_month_reads ORDER BY run_id,checkpoint")
            snapshot["stage_receipts"] = query(cursor, "SELECT partition_id,run_id,stage,payload FROM reconciliation.stages ORDER BY partition_id,stage,run_id")
            snapshot["ledger_payloads"] = query(cursor, "SELECT partition_id,revision,payload,payload_digest FROM reconciliation.commitments ORDER BY partition_id,revision")
        if source == "publication":
            snapshot["scoped_artifacts"] = query(cursor, "SELECT partition_id,revision,payload,artifact_digest FROM publication.artifacts ORDER BY partition_id,revision")
            snapshot["close_artifacts"] = query(cursor, "SELECT close_period,scope,revision,payload,artifact_digest FROM publication.close_artifacts ORDER BY close_period,scope,revision")
            snapshot["certification"] = query(cursor, "SELECT run_id,result FROM publication.certification ORDER BY run_id")
    return {"schema_version": VERSION, "scope": "single", "source_service": source, "closed": True, "events": events,
            "event_count": len(events), "protected_projection": snapshot, "captured_at_utc": datetime.now(UTC).isoformat(), **world}


if __name__ == "__main__":
    transport_snapshot.observe = observe
    transport_snapshot.main()
