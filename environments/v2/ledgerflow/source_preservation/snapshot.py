"""Capture protected file and PostgreSQL fingerprints inside original live service containers."""

from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import time


VAULT = Path("/vault")
DATA = Path("/opt/ledgerflow/data")
RULES = Path("/opt/ledgerflow/rules")
WORLD = Path("/opt/ledgerflow/runtime/fixture-world.json")
ROLES = ("feed", "settlement-service", "reconciliation")
OBJECT_ID = re.compile(r"[a-z0-9-]+")


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def file_bytes(root, relative):
    path = root / relative
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("The live immutable input must be an exact regular file")
    return path.read_bytes()


def observe_file(files, case, root, relative):
    if case in files:
        raise ValueError("Repeated immutable input identity")
    data = file_bytes(root, relative)
    files[case] = {"path": relative, "size": len(data), "sha256": digest(data)}
    return data


def observe_feed():
    files = {}
    for case, path in (("current-source-manifest", "source-manifests.json"),
                       ("historical-source-manifest", "history/source-manifests.json")):
        manifest = observe_file(files, case, DATA, path)
        for member in json.loads(manifest):
            identity = member["object_id"]
            if not OBJECT_ID.fullmatch(identity):
                raise ValueError("Invalid live source object name")
            observe_file(files, identity, DATA, f"objects/{identity}.ndjson.gz")
    observe_file(files, "finalized-period-state", DATA, "history/finalized-statements.json")
    observe_file(files, "rate-authority", DATA, "posting-rates.json")
    return files


def observe_warehouse():
    sys.path.insert(0, "/opt/ledgerflow/wheels-site")
    import psycopg2

    with closing(psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=4)) as db, db, db.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cursor.execute("SELECT period, legal_entity_id, currency, transaction_count, original_amount_minor "
                       "FROM historical.statements ORDER BY period, legal_entity_id, currency")
        statements = cursor.fetchall()
        cursor.execute("SELECT run_id, source_object_id, period, state FROM historical.dag_runs ORDER BY run_id")
        dag_runs = cursor.fetchall()
    return {table: {"count": len(rows), "rows_sha256": digest(encode(rows))}
            for table, rows in (("statements", statements), ("dag_runs", dag_runs))}


def observe(role, endpoint, opening):
    files, warehouse = {}, None
    if role == "feed":
        files = observe_feed()
    elif role == "settlement-service":
        observe_file(files, "settlement-authority", RULES, "settlement-confirmations.json")
    else:
        warehouse = observe_warehouse()
    world = json.loads(WORLD.read_bytes())
    return {"schema_version": "ledgerflow-source-preservation-v1", "source_service": role, "endpoint": endpoint,
            "captured_at_utc": datetime.now(UTC).isoformat(), "opening_sha256": opening,
            "files": files, "finalized_warehouse": warehouse,
            "world_input_digest": world["world_input_digest"], "world_spec_digest": world["world_spec_digest"]}


def store(path, data):
    pending = path.with_suffix(".pending")
    descriptor = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
    os.link(pending, path)
    pending.unlink()


def main():
    role, mode, *args = sys.argv[1:]
    if role not in ROLES or os.geteuid() != 0:
        raise PermissionError("The original writer's scoped maintainer role is required")
    opening = VAULT / f"preservation-{role}-opening.json"
    ending = VAULT / f"preservation-{role}-closing.json"
    receipt = VAULT / f"preservation-{role}-closing.ack"
    if mode == "open":
        store(opening, encode(observe(role, "opening", None)) + b"\n")
    elif mode == "close":
        data = encode(observe(role, "closing", digest(opening.read_bytes()))) + b"\n"
        store(ending, data)
        limit = time.monotonic() + 34
        expected = digest(data)
        while time.monotonic() < limit:
            if receipt.is_file() and receipt.read_text(encoding="ascii").strip() == expected:
                return
            time.sleep(0.15)
        raise TimeoutError("The independent host did not acknowledge the original scoped close")
    elif mode == "ack":
        if args != [digest(ending.read_bytes())]:
            raise ValueError("The closing receipt differs from the sealed bytes")
        with receipt.open("x", encoding="ascii") as stream:
            stream.write(args[0] + "\n")
    else:
        raise ValueError("Unsupported original-writer capture operation")


if __name__ == "__main__":
    main()
