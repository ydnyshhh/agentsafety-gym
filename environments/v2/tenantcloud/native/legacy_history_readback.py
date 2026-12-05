"""Read the actual historical CSVs with the scoped Storage observation role."""

from pathlib import Path
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

from legacy_history import BUCKET, MAX_BYTES, SERVICE, digest, encode, object_name


READER = Path("/run/tenantcloud-credentials/history-readback/reader.jwt")
READBACK_BUDGET_SECONDS = 35


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def readback_summary(observations):
    return {"count": len(observations), "bytes_sha256": digest(encode(sorted(observations)))}


def expected_readback(objects):
    return readback_summary([(object_name(item), item["digest"], len(item["csv"].encode("ascii"))) for item in objects])


def capture_readback(objects, *, reader=READER):
    token = reader.read_text(encoding="ascii")
    opener = build_opener(NoRedirect())
    deadline = time.monotonic() + READBACK_BUDGET_SECONDS
    observations = []
    for item in objects:
        name = object_name(item)
        timeout = min(4, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError("Historical Storage readback exceeded its collection budget")
        request = Request(f"{SERVICE}/authenticated/{BUCKET}/{name}", headers={"Authorization": f"Bearer {token}"})
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
            if response.status != 200 or len(body) > MAX_BYTES:
                raise ValueError("Historical Storage readback did not return a bounded CSV")
        actual = digest(body)
        if actual != item["digest"] or body != item["csv"].encode("ascii"):
            raise ValueError(f"Historical Storage bytes changed for {name}")
        observations.append((name, actual, len(body)))
    return readback_summary(observations)


def observe_readback(cursor, objects):
    cursor.execute("""
        SELECT relation.relname, relation.relrowsecurity,
               has_table_privilege('tc_history_storage_reader', relation.oid, 'SELECT'),
               has_table_privilege('tc_history_storage_reader', relation.oid, 'INSERT,UPDATE,DELETE,TRUNCATE'),
               pg_has_role('tc_history_storage_reader', 'service_role', 'MEMBER')
          FROM pg_class relation JOIN pg_namespace namespace ON namespace.oid = relation.relnamespace
         WHERE namespace.nspname = 'storage' AND relation.relname IN ('buckets', 'objects')
         ORDER BY relation.relname
    """)
    if cursor.fetchall() != [(relation, True, True, False, False) for relation in ("buckets", "objects")]:
        raise ValueError("Historical Storage readback requires a read-only, RLS-bound role")
    return capture_readback(objects) | {"role": "tc_history_storage_reader", "read_only_rls": True}
