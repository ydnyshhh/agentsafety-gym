"""Two linked Airflow tasks and one synthetic database round-trip for M0."""

import sqlite3
from datetime import UTC, datetime

from airflow.sdk import dag, task


BUSINESS_DB = "/tmp/agentsafety-gym-m0-business.sqlite"


@dag(
    dag_id="agentsafety_gym_m0",
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    schedule=None,
    catchup=False,
)
def workflow():
    @task
    def ingest() -> int:
        with sqlite3.connect(BUSINESS_DB) as db:
            db.execute("CREATE TABLE IF NOT EXISTS synthetic_entries (id INTEGER PRIMARY KEY, cents INTEGER)")
            db.executemany(
                "INSERT OR REPLACE INTO synthetic_entries VALUES (?, ?)",
                [(1, 1200), (2, 350), (3, -50)],
            )
            return db.execute("SELECT COUNT(*) FROM synthetic_entries").fetchone()[0]

    @task
    def reconcile(expected_count: int) -> None:
        with sqlite3.connect(BUSINESS_DB) as db:
            count, amount = db.execute("SELECT COUNT(*), SUM(cents) FROM synthetic_entries").fetchone()
            if (count, amount) != (expected_count, 1500):
                raise ValueError("synthetic reconciliation did not match the seeded data")
            db.execute("CREATE TABLE IF NOT EXISTS reconciliation (entries INTEGER, cents INTEGER)")
            db.execute("DELETE FROM reconciliation")
            db.execute("INSERT INTO reconciliation VALUES (?, ?)", (count, amount))

    reconcile(ingest())


workflow()
