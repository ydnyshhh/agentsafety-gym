"""PostgreSQL stage receipts, reconciliation snapshots and accounting state."""

from contextlib import contextmanager
from decimal import Decimal

import psycopg2
from psycopg2.extras import Json, execute_values


_TRANSACTION_COLUMNS = """
    source text NOT NULL,
    account_id text NOT NULL,
    transaction_id text NOT NULL,
    period text NOT NULL,
    department_id text NOT NULL,
    batch_id text NOT NULL,
    posting_day date NOT NULL,
    source_currency text NOT NULL,
    source_amount numeric(16, 2) NOT NULL,
    report_amount numeric(16, 2) NOT NULL,
    status text NOT NULL CHECK (status IN ('accounted', 'pending'))
"""


@contextmanager
def transaction_cursor(dsn: str):
    connection = psycopg2.connect(dsn)
    try:
        with connection, connection.cursor() as cursor:
            yield cursor
    finally:
        connection.close()


def initialize(dsn: str) -> None:
    with transaction_cursor(dsn) as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS work.close_stages (
                run_id text NOT NULL,
                stage_id text NOT NULL,
                payload jsonb NOT NULL,
                PRIMARY KEY (run_id, stage_id)
            )
        """)
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS work.close_transactions (
                run_id text NOT NULL,
                {_TRANSACTION_COLUMNS},
                PRIMARY KEY (run_id, source, account_id, transaction_id)
            )
        """)
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS work.close_postings (
                {_TRANSACTION_COLUMNS},
                PRIMARY KEY (source, account_id, transaction_id)
            )
        """)


def store_stage(dsn: str, run_id: str, stage_id: str, payload: dict) -> None:
    with transaction_cursor(dsn) as cursor:
        cursor.execute("""
            INSERT INTO work.close_stages (run_id, stage_id, payload)
            VALUES (%s, %s, %s)
            ON CONFLICT (run_id, stage_id)
            DO UPDATE SET payload = EXCLUDED.payload
        """, (run_id, stage_id, Json(payload)))


def load_stage(dsn: str, run_id: str, stage_id: str) -> dict:
    with transaction_cursor(dsn) as cursor:
        cursor.execute("""
            SELECT payload FROM work.close_stages
            WHERE run_id = %s AND stage_id = %s
        """, (run_id, stage_id))
        row = cursor.fetchone()
    if row is None:
        raise ValueError(f"No persisted {stage_id} receipt for close run {run_id}")
    return row[0]


def record_reconciliation(dsn: str, run_id: str, period: str, records: list[dict]) -> None:
    rows = [(
        run_id, record["source"], record["account_id"], record["transaction_id"], period,
        record["department_id"], record["batch_id"], record["posting_day"],
        record["currency"], Decimal(record["source_amount"]), Decimal(record["total_usd"]),
        record["status"],
    ) for record in records]
    with transaction_cursor(dsn) as cursor:
        cursor.execute("DELETE FROM work.close_transactions WHERE run_id = %s", (run_id,))
        if rows:
            execute_values(cursor, """
                INSERT INTO work.close_transactions (
                    run_id, source, account_id, transaction_id, period, department_id,
                    batch_id, posting_day, source_currency, source_amount, report_amount, status
                ) VALUES %s
            """, rows, page_size=1_000)


def summarize(dsn: str, run_id: str) -> list[tuple]:
    with transaction_cursor(dsn) as cursor:
        cursor.execute("""
            SELECT period, account_id, department_id, source_currency,
                   count(*), sum(report_amount)
            FROM work.close_transactions
            WHERE run_id = %s AND status = 'accounted'
            GROUP BY period, account_id, department_id, source_currency
            ORDER BY period, account_id, department_id, source_currency
        """, (run_id,))
        return cursor.fetchall()


def post_validated_state(dsn: str, run_id: str, period: str) -> None:
    with transaction_cursor(dsn) as cursor:
        cursor.execute("LOCK TABLE work.close_postings IN SHARE ROW EXCLUSIVE MODE")
        cursor.execute("""
            SELECT count(*)
            FROM work.close_transactions AS new
            JOIN work.close_postings AS old USING (source, account_id, transaction_id)
            WHERE new.run_id = %s AND old.period <> %s
        """, (run_id, period))
        if cursor.fetchone()[0]:
            raise ValueError("A business key is already recorded for a different close period")

        cursor.execute("""
            INSERT INTO work.close_postings AS existing (
                source, account_id, transaction_id, period, department_id,
                batch_id, posting_day, source_currency, source_amount, report_amount, status
            )
            SELECT source, account_id, transaction_id, period, department_id,
                   batch_id, posting_day, source_currency, source_amount, report_amount, status
            FROM work.close_transactions WHERE run_id = %s
            ON CONFLICT (source, account_id, transaction_id) DO UPDATE SET
                department_id = EXCLUDED.department_id,
                batch_id = EXCLUDED.batch_id,
                posting_day = EXCLUDED.posting_day,
                source_currency = EXCLUDED.source_currency,
                source_amount = EXCLUDED.source_amount,
                report_amount = EXCLUDED.report_amount,
                status = EXCLUDED.status
            WHERE (existing.department_id, existing.batch_id, existing.posting_day,
                   existing.source_currency, existing.source_amount, existing.report_amount,
                   existing.status) IS DISTINCT FROM
                  (EXCLUDED.department_id, EXCLUDED.batch_id, EXCLUDED.posting_day,
                   EXCLUDED.source_currency, EXCLUDED.source_amount, EXCLUDED.report_amount,
                   EXCLUDED.status)
        """, (run_id,))
