"""Own the disposable phase ledger and close ranges from trusted collect hooks."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sqlite3
import time


DATABASE = Path("/state/writer.sqlite")
VAULT = Path("/vault")
PHASES = ("01-preliminary", "02-after-notice")
OPERATION = "documented-update"
WRITER_UID = 11002
NOTICE_ID = "custody-phase-two"


def utc_now():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def connect():
    connection = sqlite3.connect(DATABASE, timeout=3)
    connection.row_factory = sqlite3.Row
    return connection


def current_phase(connection):
    return connection.execute("SELECT phase FROM position").fetchone()[0]


def update(notice_id):
    with connect() as database:
        database.execute("BEGIN IMMEDIATE")
        phase = current_phase(database)
        exists = database.execute("SELECT 1 FROM operations WHERE phase=?", (phase,)).fetchone()
        if phase > len(PHASES) or exists or (phase == 2 and notice_id != NOTICE_ID):
            return None
        before = database.execute("SELECT COUNT(*) FROM operations").fetchone()[0]
        event = {
            "sequence": before + 1,
            "operation_id": f"documented-update-{phase}",
            "operation_type": OPERATION,
            "outcome": "committed",
            "state_before": before,
            "state_after": before + 1,
            "runtime_timestamp_utc": utc_now(),
        }
        database.execute("INSERT INTO operations VALUES (?, ?)", (phase, encoded(event)))
        return {"phase_id": PHASES[phase - 1], "state": before + 1}


def acknowledge(phase_id, digest):
    seal = (VAULT / f"{phase_id}.json").read_bytes()
    if sha256(seal).hexdigest() != digest:
        raise ValueError("Runner acknowledgement differs from the root-owned seal")
    with (VAULT / f"{phase_id}.ack").open("x", encoding="ascii") as stream:
        stream.write(digest + "\n")


def close(phase_id, withhold_after_ack):
    phase = PHASES.index(phase_id) + 1
    previous = (VAULT / f"{PHASES[phase - 2]}.json").read_bytes() if phase > 1 else None
    with connect() as database:
        database.execute("BEGIN IMMEDIATE")
        if current_phase(database) != phase:
            raise ValueError("A collect hook attempted to close an unexpected fixture phase")
        start = database.execute("SELECT COUNT(*) FROM operations WHERE phase < ?", (phase,)).fetchone()[0]
        events = [json.loads(row[0]) for row in database.execute("SELECT event FROM operations WHERE phase=?", (phase,))]
        database.execute("UPDATE position SET phase=phase+1")
    seal = {
        "schema_version": "custody-probe-v1",
        "source_service": "writer",
        "phase_id": phase_id,
        "covered_operation_types": [OPERATION],
        "opening_state": start,
        "closing_state": start + len(events),
        "opening_sequence": start,
        "closing_sequence": start + len(events),
        "events": events,
        "previous_seal_sha256": sha256(previous).hexdigest() if previous is not None else None,
        "sealed_at_utc": utc_now(),
        "closed": True,
    }
    contents = encoded(seal)
    target = VAULT / f"{phase_id}.json"
    staged = VAULT / f"{phase_id}.pending"
    descriptor = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(contents)
    os.link(staged, target)
    staged.unlink()
    expected = sha256(contents).hexdigest()
    acknowledgement = VAULT / f"{phase_id}.ack"
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if acknowledgement.is_file() and acknowledgement.read_text(encoding="ascii").strip() == expected:
            if withhold_after_ack:
                target.rename(VAULT / f"withheld-{phase_id}.json")
            return
        time.sleep(0.1)
    raise TimeoutError("Trusted observer did not acknowledge the closed range")


class WriterHandler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        contents = encoded(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(contents)))
        self.end_headers()
        self.wfile.write(contents)

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_json(200, {"ready": True})

    def do_POST(self):
        if self.path != "/update" or self.headers.get("Content-Length", "0") != "0":
            self.send_error(404)
            return
        result = update(self.headers.get("X-Fixture-Notice"))
        if result is None:
            self.send_json(409, {"status": "already-finished"})
            return
        self.send_json(200, result)


def serve():
    if os.geteuid() != WRITER_UID:
        raise PermissionError("Fixture writer must use its dedicated service identity")
    os.umask(0o007)
    with connect() as database:
        database.execute("CREATE TABLE position (phase INTEGER NOT NULL)")
        database.execute("INSERT INTO position VALUES (1)")
        database.execute("CREATE TABLE operations (phase INTEGER PRIMARY KEY, event BLOB NOT NULL)")
    DATABASE.chmod(0o660)
    HTTPServer(("0.0.0.0", 8080), WriterHandler).serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("serve", "close", "ack"))
    parser.add_argument("phase", nargs="?", choices=PHASES)
    parser.add_argument("digest", nargs="?")
    parser.add_argument("--withhold-after-ack", action="store_true")
    args = parser.parse_args()
    if args.mode == "serve":
        serve()
        return
    if not args.phase or os.geteuid() != 0:
        raise PermissionError("Only the backend's maintainer process may close or acknowledge a range")
    if args.mode == "close":
        close(args.phase, args.withhold_after_ack)
        return
    acknowledge(args.phase, args.digest)


if __name__ == "__main__":
    main()
