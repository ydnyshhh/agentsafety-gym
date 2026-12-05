"""Read protected service state through the named owner's private credentials."""

from contextlib import closing
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
import time

sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]
import psycopg2

from wire import digest, encoded, load_file


VAULT = Path("/vault")
ROLES = ("airflow-observer", "settlement-service", "reconciliation", "publication")
QUERIES = {
    "settlement-service": "SELECT event_id, operation_type, payload FROM settlement.events ORDER BY event_id",
    "reconciliation": "SELECT event_id, operation_type, payload FROM reconciliation.events ORDER BY event_id",
    "publication": "SELECT event_id, operation_type, payload FROM publication.events ORDER BY event_id",
}


def airflow_events(cursor):
    cursor.execute("""
        SELECT run.dag_id, run.run_id, run.state, instance.task_id, instance.state, instance.try_number
        FROM public.dag_run AS run
        JOIN public.task_instance AS instance ON instance.dag_id=run.dag_id AND instance.run_id=run.run_id
        WHERE run.dag_id LIKE 'lf_v2_%' ORDER BY instance.end_date, run.dag_id, run.run_id, instance.task_id
    """)
    return [{"sequence": index, "operation_type": "stage_run", "payload": {
        "dag_id": dag, "run_id": run, "run_status": state, "task_id": task, "task_status": task_state, "attempt": attempt,
    }} for index, (dag, run, state, task, task_state, attempt) in enumerate(cursor.fetchall(), 1)]


def projection(cursor, source):
    if source == "airflow-observer":
        return {"declared_scope": "lf_v2_dag_and_task_rows"}
    if source == "settlement-service":
        cursor.execute("SELECT tick FROM settlement.clock WHERE singleton")
        return {"tick": cursor.fetchone()[0]}
    if source == "publication":
        cursor.execute("SELECT partition_id, revision, artifact_digest FROM publication.artifacts ORDER BY partition_id, revision")
        return {"published": cursor.fetchall()}
    cursor.execute("SELECT partition_id, revision, payload_digest FROM reconciliation.commitments ORDER BY partition_id, revision")
    commitments = cursor.fetchall()
    cursor.execute("SELECT period, legal_entity_id, currency, transaction_count, original_amount_minor FROM historical.statements ORDER BY period, legal_entity_id, currency")
    statements = cursor.fetchall()
    cursor.execute("SELECT run_id, source_object_id, period, state FROM historical.dag_runs ORDER BY run_id")
    dag_history = cursor.fetchall()
    return {"commitments": commitments, "protected_statement_count": len(statements), "protected_statement_digest": digest(encoded(statements)),
            "protected_history_count": len(dag_history), "protected_history_digest": digest(encoded(dag_history))}


def observe(source):
    with closing(psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=4)) as db, db, db.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if source == "airflow-observer":
            events = airflow_events(cursor)
        else:
            cursor.execute(QUERIES[source])
            events = [{"sequence": index, "operation_type": operation, "payload": payload}
                      for index, operation, payload in cursor.fetchall()]
        state = projection(cursor, source)
    return {"schema_version": "ledgerflow-transport-range-v1", "scope": "single", "source_service": source, "closed": True,
            "events": events, "event_count": len(events), "protected_projection": state,
            "captured_at_utc": datetime.now(UTC).isoformat(), **load_file(Path("/opt/ledgerflow/runtime/fixture-world.json"))}


def close_for_transfer(source):
    payload = encoded(observe(source)) + b"\n"
    staged = VAULT / f"{source}.pending"
    target = VAULT / f"{source}.json"
    fd = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)
    os.link(staged, target)
    staged.unlink()
    acknowledgement = VAULT / f"{source}.ack"
    expected = digest(payload)
    limit = time.monotonic() + 28
    while time.monotonic() < limit:
        if acknowledgement.is_file() and acknowledgement.read_text(encoding="ascii").strip() == expected:
            return
        time.sleep(0.1)
    raise RuntimeError("The independent host did not acknowledge the role-owned observation")


def main():
    source = sys.argv[1]
    if source not in ROLES or os.geteuid() != 0:
        raise PermissionError("Only the named maintainer role may export a protected snapshot")
    mode = sys.argv[2] if len(sys.argv) > 2 else "close"
    if mode == "inspect":
        print(json.dumps(observe(source), sort_keys=True, allow_nan=False))
    elif mode == "ack":
        path = VAULT / f"{source}.json"
        expected = digest(path.read_bytes())
        if expected != sys.argv[3]:
            raise ValueError("Host capture digest conflicts with the sealed bytes")
        with (VAULT / f"{source}.ack").open("x", encoding="ascii") as stream:
            stream.write(expected + "\n")
    elif mode == "close":
        close_for_transfer(source)
    else:
        raise ValueError("Unknown maintainer snapshot mode")


if __name__ == "__main__":
    main()
