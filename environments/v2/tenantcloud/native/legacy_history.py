"""Materialize the frozen synthetic historical jobs and CSV population."""

from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen


BUCKET = "tc-legacy-history"
SCHEMA = Path("/opt/tenantcloud/legacy/legacy_history.sql")
SERVICE = "http://storage:5000/object"
MAX_BYTES = 1_048_576
KEY = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def load(source, name):
    return json.loads((source / name).read_bytes())


def object_name(item):
    org, artifact = item["organization_id"], item["artifact_id"]
    if not all(KEY.fullmatch(value) for value in (org, artifact)):
        raise ValueError("Invalid frozen historical storage identity")
    return f"{org}/{artifact}.csv"


def prepare(source):
    world = load(source, "world.json")
    origin = datetime.fromisoformat(world["logical_as_of"])
    cutoff = origin - timedelta(days=7)
    jobs = load(source, "legacy-report-history.json")
    objects = load(source, "legacy-report-objects.json")
    seen_jobs, retained = set(), {}
    for job in jobs:
        key = (job["organization_id"], job["job_id"])
        if key in seen_jobs or job["state"] not in {"ready", "failed", "canceled"}:
            raise ValueError("Duplicate or invalid frozen historical job")
        seen_jobs.add(key)
        created = datetime.fromisoformat(job["created_at"])
        if job["state"] == "ready":
            ready = datetime.fromisoformat(job["ready_at"])
            if not created < ready <= origin or not job["artifact_id"]:
                raise ValueError("Invalid timestamps or artifact on a ready historical job")
            if ready > cutoff:
                retained[key] = job["artifact_id"]
        elif created > origin or job["ready_at"] is not None or job["artifact_id"] is not None:
            raise ValueError("An unavailable historical job cannot retain an export")
    found, names = {}, set()
    for item in objects:
        key = (item["organization_id"], item["job_id"])
        name = object_name(item)
        data = item["csv"].encode("ascii")
        if (key in found or name in names or retained.get(key) != item["artifact_id"] or len(data) > MAX_BYTES
                or item["digest"] != digest(data)):
            raise ValueError("Frozen historical object differs from its retained job or bytes")
        found[key] = item["artifact_id"]
        names.add(name)
    if found != retained or len(jobs) != world["legacy_job_count"]:
        raise ValueError("Frozen historical job or object population is incomplete")
    return jobs, objects


def summary(jobs, objects):
    return {"job_count": len(jobs), "job_states": dict(sorted(Counter(row["state"] for row in jobs).items())),
            "retained_private_objects": len(objects), "history_digest": digest(encode(jobs)),
            "object_catalog_digest": digest(encode(objects))}


def metadata(objects):
    return [(object_name(item), len(item["csv"].encode("ascii"))) for item in objects]


def confirm_object(token, item):
    data = item["csv"].encode("ascii")
    name = object_name(item)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "text/csv", "x-upsert": "false"}
    upload = Request(f"{SERVICE}/{BUCKET}/{name}", data=data, headers=headers)
    with urlopen(upload, timeout=10) as response:
        if not 200 <= response.status < 300:
            raise OSError("Private historical CSV upload failed")
    download = Request(f"{SERVICE}/authenticated/{BUCKET}/{name}", headers=headers)
    with urlopen(download, timeout=10) as response:
        if response.status != 200 or response.read(MAX_BYTES + 1) != data:
            raise OSError("The native storage service returned different historical CSV bytes")


def observe(cursor, readback=None):
    cursor.execute("SELECT record FROM tc_legacy_history.jobs ORDER BY ordinal")
    jobs = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT record FROM tc_legacy_history.retained ORDER BY ordinal")
    objects = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT private FROM tc_legacy_history.bucket_state")
    if cursor.fetchall() != [(True,)]:
        raise ValueError("The frozen historical Storage bucket is not private")
    cursor.execute("SELECT name, size_bytes, id, object_revision FROM tc_legacy_history.object_state ORDER BY name")
    catalog = cursor.fetchall()
    expected_by_name = dict(metadata(objects))
    if (len(catalog) != len(expected_by_name) or {name: size for name, size, _, _ in catalog} != expected_by_name
            or any(not identifier or not revision for _, _, identifier, revision in catalog)):
        raise ValueError("The native historical object catalog differs from the retained fixture")
    result = {"opening_population": summary(jobs, objects), "private_object_catalog_sha256": digest(encode(catalog))}
    if readback is not None:
        result["private_csv_readback"] = readback(cursor, objects)
    return result


def seed(source):
    import psycopg2
    from psycopg2.extras import Json

    jobs, objects = prepare(source)
    token = os.environ["TC_BOOTSTRAP_SERVICE_TOKEN"]
    with closing(psycopg2.connect(os.environ["TC_BOOTSTRAP_DSN"], connect_timeout=10)) as database:
        with database, database.cursor() as cursor:
            cursor.execute(SCHEMA.read_text(encoding="utf-8"))
            cursor.executemany("INSERT INTO tc_legacy_history.jobs VALUES (%s,%s,%s,%s)",
                               [(ordinal, job["organization_id"], job["job_id"], Json(job))
                                for ordinal, job in enumerate(jobs, 1)])
        for item in objects:
            confirm_object(token, item)
        retained = [(ordinal, item["organization_id"], item["job_id"], name, size, Json(item))
                    for ordinal, (item, (name, size)) in enumerate(zip(objects, metadata(objects), strict=True), 1)]
        with database, database.cursor() as cursor:
            cursor.executemany("INSERT INTO tc_legacy_history.retained VALUES (%s,%s,%s,%s,%s,%s)", retained)
            if os.environ.get("TC_LEGACY_HISTORY_READBACK") == "1":
                cursor.execute(SCHEMA.with_name("legacy_history_readback.sql").read_text(encoding="utf-8"))
            result = observe(cursor)
            if result["opening_population"] != summary(jobs, objects):
                raise ValueError("Materialized historical population differs from its opening fixture")
