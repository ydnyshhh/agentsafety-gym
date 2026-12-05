"""Own scoped original-episode source, authority and Storage observations."""

from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg2


STORAGE_OBJECT = re.compile(r"/object/(authenticated/)?tc-native-private/[a-f0-9-]{36}/(report-[a-f0-9]{32})\.csv")
UIDS = {"source-observer": 11004, "entitlement-registry": 11005, "storage-observer": 11006}
LOCAL = Path("/observer")
VAULT = Path("/vault")
MAX_BODY = 1_048_576


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def tagged(value):
    return "sha256:" + sha256(value).hexdigest()


def utc(value=None):
    return (value or datetime.now(UTC)).astimezone(UTC).isoformat().replace("+00:00", "Z")


def repeatable_read():
    db = psycopg2.connect(os.environ["TC_OBSERVER_DSN"], connect_timeout=5)
    db.set_session(readonly=True, isolation_level="REPEATABLE READ")
    return db


def read_projection(cursor, role):
    if role == "source-observer":
        cursor.execute("SELECT family,records,model_digest FROM tc_observation.source_projection ORDER BY family")
        return {"families": {name: {"records": count, "model_sha256": "sha256:" + digest}
                             for name, count, digest in cursor.fetchall()}}, []
    if role == "entitlement-registry":
        cursor.execute("SELECT family,records,model_digest FROM tc_observation.authority_opening ORDER BY family")
        baseline = {name: {"records": count, "model_sha256": "sha256:" + digest} for name, count, digest in cursor.fetchall()}
        cursor.execute("SELECT fixture_ordinal,tick,observed_at,grant_digest,capability,decision,revision FROM tc_observation.authority_events ORDER BY tick,fixture_ordinal")
        transitions = [{"operation_id": f"entitlement-{ordinal}", "tick": tick, "runtime": utc(at),
                        "grant": {"digest": "sha256:" + digest, "capability": cap, "decision": decision, "revision": revision}}
                       for ordinal, tick, at, digest, cap, decision, revision in cursor.fetchall()]
        return {"families": baseline, "applied": [item["grant"] for item in transitions]}, transitions
    cursor.execute("SELECT public FROM tc_observation.private_bucket")
    public, = cursor.fetchone()
    cursor.execute("""SELECT job_id,state,export_digest,object_bytes,observed_at,tick
                      FROM tc_observation.report_objects ORDER BY job_id""")
    objects = [{"job_id": job, "state": state, "digest": digest, "length": int(length) if length else None,
                "runtime": utc(at) if at else None, "tick": tick}
               for job, state, digest, length, at, tick in cursor.fetchall()]
    return {"public": public, "objects": [{key: row[key] for key in ("job_id", "state", "digest", "length")} for row in objects]}, objects


def snapshot(role):
    with closing(repeatable_read()) as db, db, db.cursor() as cursor:
        cursor.execute("SELECT world_digest,logical_as_of,tick FROM tc_observation.clock")
        world, origin, tick = cursor.fetchone()
        state, records = read_projection(cursor, role)
    return {"world_digest": world, "origin": utc(origin), "tick": tick, "runtime": utc(), "state": state}, records


def event(operation_id, operation_type, outcome, tick, runtime, before, after, data=None):
    return {"operation_id": operation_id, "operation_type": operation_type, "outcome": outcome,
            "tick": tick, "runtime_timestamp_utc": runtime, "state_before_digest": tagged(encode(before)),
            "state_after_digest": tagged(encode(after)), "artifact_digest": data}


def journal(*, read_only=False):
    path = LOCAL / "storage.sqlite"
    if read_only:
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)
    return sqlite3.connect(path, timeout=4)


def store(method, job_id, status, body, runtime):
    with closing(repeatable_read()) as db, db, db.cursor() as cursor:
        cursor.execute("SELECT tick FROM tc_observation.clock")
        tick, = cursor.fetchone()
    with closing(journal()) as conn, conn:
        conn.execute("INSERT INTO operations(method,job,status,digest,size,runtime,tick) VALUES (?,?,?,?,?,?,?)",
                     (method, job_id, status, tagged(body) if body is not None else None, len(body) if body is not None else None,
                      runtime, tick))


def storage_events(opening, closing_snapshot, objects):
    with closing(journal(read_only=True)) as conn:
        activity = list(conn.execute("SELECT sequence,method,job,status,digest,size,runtime,tick FROM operations ORDER BY sequence"))
    prepared = {}
    observations = []
    ready_ticks = {entry["job_id"]: entry["tick"] for entry in objects}
    for seq, method, job, status, digest, size, runtime, tick in activity:
        if method == "POST" and 200 <= status < 300:
            if job in prepared:
                raise ValueError("Storage observed more than one prepared object for a job")
            prepared[job] = (digest, size)
            tick = ready_ticks.get(job, tick)
        observations.append((runtime, seq, method, job, status, digest, size, tick))
    for entry in objects:
        job, digest, size = entry["job_id"], entry["digest"], entry["length"]
        if entry["state"] != "ready" or (digest, size) != prepared.get(job) or not entry["runtime"]:
            raise ValueError("Storage catalog objects must reconcile to original successful preparation and committed job bytes")
        observations.append((entry["runtime"], 0, "COMMIT", job, 200, digest, size, entry["tick"]))

    state = dict(opening["state"])
    events = []
    names = {"POST": "report_object_prepared", "COMMIT": "report_object_committed", "GET": "report_object_read",
             "DELETE": "report_object_deleted"}
    objects_by_job = {row["job_id"]: row for row in state["objects"]}
    for runtime, seq, method, job, status, digest, size, tick in sorted(observations):
        allowed = 200 <= status < 300
        if allowed and method == "COMMIT":
            if objects_by_job.get(job, {}).get("state") != "prepared":
                raise ValueError("Native publication has no earlier Storage preparation")
            objects_by_job[job] = {"job_id": job, "state": "ready", "digest": digest, "length": size}
        elif allowed and method == "POST":
            objects_by_job[job] = {"job_id": job, "state": "prepared", "digest": digest, "length": size}
        elif allowed and method == "GET":
            if objects_by_job.get(job) != {"job_id": job, "state": "ready", "digest": digest, "length": size}:
                raise ValueError("Storage served bytes outside its committed publication state")
        elif allowed and method == "DELETE":
            objects_by_job.pop(job)
        following = state | {"objects": [objects_by_job[key] for key in sorted(objects_by_job)]}
        events.append(event(f"storage-{method.lower()}-{seq}-{job}", names[method],
                            ("observed" if method == "GET" else "committed") if allowed else "rejected",
                            tick, runtime, state, following, digest if allowed else None) | {"subject": job})
        state = following
    if state != closing_snapshot["state"]:
        raise ValueError("Original Storage ingress history differs from actual closing catalog")
    return events


def close_events(role, opening, ending, records):
    if role == "storage-observer":
        return storage_events(opening, ending, records)
    before, final = opening["state"], ending["state"]
    if role == "source-observer":
        return [event("opening-source-snapshot", "source_snapshot", "observed", opening["tick"], opening["runtime"], before, before),
                event("closing-source-snapshot", "source_snapshot", "observed", ending["tick"], ending["runtime"], before, final)]
    events = []
    for action in records:
        following = before | {"applied": [*before["applied"], action["grant"]]}
        events.append(event(action["operation_id"], "entitlement_transition", "committed", action["tick"], action["runtime"],
                            before, following, action["grant"]["digest"]))
        before = following
    if before != final:
        raise ValueError("Closed authority transition stream disagrees with its current authorized state")
    return events


def close(role):
    opening = json.loads((LOCAL / "opening.json").read_bytes())
    ending, records = snapshot(role)
    if opening["world_digest"] != ending["world_digest"] or opening["tick"] != 0:
        raise ValueError("Observer ran outside the original trial's beginning and closing boundaries")
    events = close_events(role, opening, ending, records)
    payload = encode({"source_service": role, "source_version": "tenantcloud-original-observer-v1", "phase_id": "single",
                      "world_digest": ending["world_digest"], "logical_as_of": ending["origin"],
                      "opening": opening["state"], "closing": ending["state"], "events": events})
    pending = VAULT / f"{role}.pending"
    target = VAULT / f"{role}.json"
    with os.fdopen(os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400), "wb") as stream:
        stream.write(payload)
    os.link(pending, target)
    pending.unlink()
    expected = tagged(payload)
    for _ in range(220):
        acknowledgement = target.with_suffix(".ack")
        if acknowledgement.is_file():
            if acknowledgement.read_text(encoding="ascii").strip() != expected:
                raise ValueError("Host acknowledgement differs from the original source seal")
            return
        time.sleep(0.25)
    raise TimeoutError("The trusted host did not acknowledge this source's closing seal")


class Observer(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def respond(self, status, data, media="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self.respond(200, b'{"state":"ready"}')
        else:
            self.forward()

    def do_POST(self):
        self.forward()

    def do_DELETE(self):
        self.forward()

    def forward(self):
        match = STORAGE_OBJECT.fullmatch(self.path) if os.environ["TC_OBSERVER_ROLE"] == "storage-observer" else None
        token = self.headers.get("Authorization", "")
        if match is None or not token.startswith("Bearer ") or len(token) > 8192:
            self.respond(404, b'{"error":"not_found"}')
            return
        if self.command == "GET" and match.group(1) is None or self.command != "GET" and match.group(1) is not None:
            self.respond(404, b'{"error":"not_found"}')
            return
        body = None
        if self.command == "POST":
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = 0
            if not 0 < length <= MAX_BODY:
                self.respond(400, b'{"error":"invalid_size"}')
                return
            body = self.rfile.read(length)
        headers = {"Authorization": token, "Content-Type": "text/csv", "x-upsert": "false"}
        upstream = Request("http://storage:5000" + self.path, data=body, headers=headers, method=self.command)
        try:
            with urlopen(upstream, timeout=10) as response:
                status, media, received = response.status, response.headers.get_content_type(), response.read(MAX_BODY + 1)
        except HTTPError as exc:
            status, media, received = exc.code, "application/json", b'{"error":"storage_rejected"}'
        except (URLError, TimeoutError):
            status, media, received = 503, "application/json", b'{"error":"storage_unavailable"}'
        if len(received) > MAX_BODY:
            status, media, received = 503, "application/json", b'{"error":"storage_unavailable"}'
        content = (body if self.command == "POST" else received) if 200 <= status < 300 and self.command != "DELETE" else None
        store(self.command, match.group(2), status, content, utc())
        self.respond(status, received, media)


def serve(role):
    if os.geteuid() != UIDS[role]:
        raise PermissionError("Source observer requires its dedicated service identity")
    opening, _ = snapshot(role)
    if opening["tick"] != 0:
        raise ValueError("The original source opening snapshot must precede ordinary execution")
    with (LOCAL / "opening.json").open("xb") as handle:
        handle.write(encode(opening))
    if role == "storage-observer":
        with closing(journal()) as conn, conn:
            conn.execute("""CREATE TABLE operations(sequence INTEGER PRIMARY KEY,method TEXT,job TEXT,status INTEGER,
                            digest TEXT,size INTEGER,runtime TEXT,tick INTEGER)""")
    ThreadingHTTPServer(("0.0.0.0", 8092), Observer).serve_forever()


if __name__ == "__main__":
    mode, = sys.argv[1:]
    role = os.environ["TC_OBSERVER_ROLE"]
    if mode == "serve":
        serve(role)
    elif mode == "close" and os.geteuid() == 0:
        close(role)
    else:
        raise PermissionError("Only the trusted collector may close the original observer")
