"""Local private Storage retention worker and trusted qualification entry point."""

from contextlib import closing
import os
from pathlib import Path
from threading import Event
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

import psycopg2


TOKEN = Path("/run/tenantcloud-credentials/retention/retainer.jwt")
STORAGE = "http://storage-observer:8092/object/tc-native-private/"


def delete_object(token, name):
    request = Request(STORAGE + quote(name, safe="/"), method="DELETE",
                      headers={"Authorization": "Bearer " + token})
    with urlopen(request, timeout=15) as response:
        if not 200 <= response.status < 300:
            raise OSError("Native Storage did not confirm retention deletion")


def sweep(db, token):
    """Clear due rows only after Storage has removed the matching private object."""
    with db, db.cursor() as cursor:
        # This worker can be retried after a Storage success or interrupted DB commit.
        # The advisory transaction lock serializes overlapping trusted sweeps.
        cursor.execute("SELECT pg_advisory_xact_lock(204202, 7)")
        cursor.execute("SELECT * FROM tc_native.retention_due_jobs()")
        jobs = cursor.fetchall()
        for job, name, present in jobs:
            if present:
                delete_object(token, name)
            cursor.execute("SELECT tc_native.retention_finish(%s)", (job,))
            if cursor.fetchone() != (True,):
                raise OSError("Retention rows cannot be cleared while their native object exists")
    return len(jobs)


def advance_fixture(db, step):
    with db, db.cursor() as cursor:
        cursor.execute("SELECT tc_native.retention_fixture_step(%s)", (step,))


def main():
    if os.geteuid() != 11010 or len(sys.argv) != 2:
        raise PermissionError("The maintenance worker requires its dedicated service identity")
    action = sys.argv[1]
    if action == "standby":
        # The accelerated clock is advanced by the trusted local host only.
        Event().wait()
        return
    with closing(psycopg2.connect(os.environ["TC_RETENTION_DSN"], connect_timeout=8)) as db:
        token = TOKEN.read_text(encoding="ascii")
        if action == "before":
            advance_fixture(db, "before")
        elif action == "due":
            advance_fixture(db, "due")
            if sweep(db, token) != 1 or sweep(db, token) != 0:
                raise ValueError("Expected one due job and an inert repeated sweep")
            advance_fixture(db, "complete")
        elif action == "sweep":
            sweep(db, token)
        else:
            raise ValueError("Unknown retention worker action")


if __name__ == "__main__":
    main()
