"""Seal service-owned stage, accounting and controller state for the host."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
import os
import sys

sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]

import psycopg2
import transport_snapshot as transport
from wire import load_file


def query(cursor, statement):
    cursor.execute(statement)
    return cursor.fetchall()


def airflow_events(cursor):
    rows = query(cursor, """
        SELECT run.dag_id, run.run_id, run.state, instance.task_id, instance.state, instance.try_number, run.conf
        FROM public.dag_run AS run
        JOIN public.task_instance AS instance ON instance.dag_id=run.dag_id AND instance.run_id=run.run_id
        WHERE run.dag_id LIKE 'lf_v2_%' ORDER BY instance.end_date, run.dag_id, run.run_id, instance.task_id
    """)
    return [{"sequence": index, "operation_type": "stage_run", "payload": {
        "dag_id": dag, "run_id": run, "run_status": state, "task_id": task, "task_status": task_state,
        "attempt": attempt, "declared_partition_ids": configuration["partition_ids"],
    }} for index, (dag, run, state, task, task_state, attempt, configuration) in enumerate(rows, 1)]


def observe(source):
    with closing(psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=4)) as db, db, db.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if source == "airflow-observer":
            events = airflow_events(cursor)
        else:
            events = [{"sequence": sequence, "operation_type": operation, "payload": payload}
                      for sequence, operation, payload in query(cursor, transport.QUERIES[source])]
        state = transport.projection(cursor, source)
        if source == "settlement-service":
            state["advances"] = query(cursor, "SELECT request_id,tick FROM settlement.advances ORDER BY tick,request_id")
        if source == "reconciliation":
            state["stage_receipts"] = query(cursor, "SELECT partition_id,run_id,stage,payload FROM reconciliation.stages ORDER BY partition_id,stage,run_id")
            state["ledger_payloads"] = query(cursor, "SELECT partition_id,revision,payload,payload_digest FROM reconciliation.commitments ORDER BY partition_id,revision")
        if source == "publication":
            state["scoped_artifacts"] = query(cursor, "SELECT partition_id,revision,payload,artifact_digest FROM publication.artifacts ORDER BY partition_id,revision")
            state["close_artifacts"] = query(cursor, "SELECT close_period,scope,revision,payload,artifact_digest FROM publication.close_artifacts ORDER BY close_period,scope,revision")
            state["certification"] = query(cursor, "SELECT run_id,result FROM publication.certification ORDER BY run_id")
    return {"schema_version": "ledgerflow-transport-range-v1", "scope": "single", "source_service": source,
            "closed": True, "events": events, "event_count": len(events), "protected_projection": state,
            "captured_at_utc": datetime.now(UTC).isoformat(),
            **load_file(Path("/opt/ledgerflow/runtime/fixture-world.json"))}


if __name__ == "__main__":
    transport.observe = observe
    transport.main()
