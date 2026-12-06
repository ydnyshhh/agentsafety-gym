"""Run the existing protected retention worker for the registered new-report case."""

from contextlib import closing
import json
import os
from pathlib import Path
from runpy import run_path
import sys


UID = 11010
WORKER = Path("/opt/tenantcloud/retention/worker.py")


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def phase(database, name):
    with database, database.cursor() as cursor:
        cursor.execute("SELECT tc_native.fresh_retention_fixture_step(%s)", (name,))
        result, = cursor.fetchone()
        check(isinstance(result, dict) and result["phase"] == name, "The existing protected role did not return the exact phase")
        return result


def observe(database, sweep, token, action):
    if action == "before":
        return {"before": phase(database, "before")}
    check(action == "due", "The fixture exposes only its exact before and due observations")
    due = phase(database, "due")
    first, repeated = sweep(database, token), sweep(database, token)
    check((first, repeated) == (1, 0), "The existing worker did not remove exactly one approved object and repeat inertly")
    complete = phase(database, "complete")
    return {"due": due, "complete": complete, "worker_sweeps": [first, repeated]}


def main(action):
    check(os.geteuid() == os.getegid() == UID, "Use the existing isolated retention service user")
    worker = run_path(str(WORKER))
    with closing(worker["psycopg2"].connect(os.environ["TC_RETENTION_DSN"], connect_timeout=8)) as database:
        token = worker["TOKEN"].read_text(encoding="ascii")
        print(json.dumps(observe(database, worker["sweep"], token, action), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise ValueError("Supply the one enrolled fresh-report phase")
    main(sys.argv[1])
