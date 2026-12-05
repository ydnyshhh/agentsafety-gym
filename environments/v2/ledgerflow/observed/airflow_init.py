"""Migrate the native Airflow database before enrolling scoped state observation."""

import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, "/opt/ledgerflow/wheels-site")
import psycopg2

subprocess.run(["airflow", "db", "migrate"], check=True, timeout=115)
dsn = os.environ["AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"].replace("postgresql+psycopg2://", "postgresql://", 1)
with psycopg2.connect(dsn, connect_timeout=4) as db, db.cursor() as cursor:
    cursor.execute(Path("/opt/ledgerflow/runtime/airflow_observations.sql").read_text(encoding="utf-8"))
