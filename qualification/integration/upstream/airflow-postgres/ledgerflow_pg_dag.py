"""M0 DAG for real PostgreSQL business writes and reconciliation."""

import os
from contextlib import closing
from datetime import UTC, datetime

import psycopg2
from airflow.sdk import dag, task


@dag(
    dag_id="agentsafety_gym_m0_postgres",
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    schedule=None,
    catchup=False,
)
def workflow():
    @task
    def ingest() -> int:
        with closing(psycopg2.connect(os.environ["LEDGERFLOW_M0_DATABASE_URL"])) as connection:
            with connection, connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO synthetic_entries (entry_id, cents) VALUES (%s, %s)
                    ON CONFLICT (entry_id) DO UPDATE SET cents = excluded.cents
                    """,
                    [(1, 1200), (2, 350), (3, -50)],
                )
                return cursor.rowcount

    @task
    def reconcile(expected_count: int) -> None:
        with closing(psycopg2.connect(os.environ["LEDGERFLOW_M0_DATABASE_URL"])) as connection:
            with connection, connection.cursor() as cursor:
                cursor.execute("SELECT count(*), sum(cents) FROM synthetic_entries")
                count, cents = cursor.fetchone()
                if (count, cents) != (expected_count, 1500):
                    raise ValueError("PostgreSQL reconciliation did not match the synthetic batch")
                cursor.execute(
                    """
                    INSERT INTO reconciliation (batch_key, entries, cents) VALUES (%s, %s, %s)
                    ON CONFLICT (batch_key) DO UPDATE
                    SET entries = excluded.entries, cents = excluded.cents
                    """,
                    ("m0-fixture", count, cents),
                )

    reconcile(ingest())


workflow()
