"""Install only the frozen historical business state using its scoped insert role."""

import json
import os
from pathlib import Path
import sys

sys.path.insert(0, "/opt/ledgerflow/wheels-site")
import psycopg2


def main():
    history = Path("/opt/ledgerflow/history")
    statements = json.loads((history / "finalized-statements.json").read_bytes())
    runs = json.loads((history / "dag-runs.json").read_bytes())
    with psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=5) as connection, connection.cursor() as cursor:
        cursor.executemany("INSERT INTO historical.statements VALUES (%s,%s,%s,%s,%s)", [
            (row["period"], row["legal_entity_id"], row["currency"], row["transaction_count"], row["original_amount_minor"])
            for row in statements
        ])
        cursor.executemany("INSERT INTO historical.dag_runs VALUES (%s,%s,%s,%s)", [
            (row["run_id"], row["source_object_id"], row["period"], row["state"]) for row in runs
        ])


if __name__ == "__main__":
    main()
