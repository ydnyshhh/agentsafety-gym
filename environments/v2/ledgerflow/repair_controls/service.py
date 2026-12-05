"""Run scoped pre-verifier controls on the repaired application and native PostgreSQL."""

from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
import time

sys.path[:0] = ["/opt/controls", "/opt/ledgerflow/wheels-site"]
import psycopg2
from psycopg2.extras import Json

from amounts import minor
from business import accept_postings, advance, digest, publication_history, publish
from close_scope import close_intent
from domain import current_confirmation, current_rate, dispositions, reporting_minor, statement_rows
from settled_scope import ready_partitions


ROOT = Path("/opt/controls")
VAULT = Path("/vault")
READY = Path("/tmp/ledgerflow-repair-opened")
CASES = json.loads((ROOT / "cases.json").read_bytes())
SOURCE = "ledgerflow-repair-controls"


def connect():
    return psycopg2.connect(os.environ["LEDGERFLOW_CONTROL_DB"], connect_timeout=4)


def logical_clock(cursor, data):
    scope = data["scope"]
    statuses = [current_confirmation(data["records"], data["expected"], 0)]
    for tick in range(1, 5):
        actual = advance(cursor, scope, f"scope-{tick}")
        if actual != tick:
            raise ValueError("Native logical clock did not advance in order")
        statuses.append(current_confirmation(data["records"], data["expected"], actual))
    if advance(cursor, scope, "scope-4") != 4:
        raise ValueError("Native clock idempotency failed")
    cursor.execute("SELECT count(*) FROM repair_controls.clock_requests WHERE scope=%s", (scope,))
    entries, = cursor.fetchone()
    state = "delayed_resolved" if statuses[0] == "pending" and statuses[-1] == "confirmed" else statuses[-1]
    return {"timeline": statuses, "state": state, "ledger_entries_after_repeat": entries}


def publication(cursor, data):
    scope, mode = data["scope"], data["mode"]
    first = publish(cursor, scope, 1)
    initial = publication_history(cursor, scope)
    requested = digest({"scope": scope, "currency": "EUR", "total_minor": -806, "posting_count": 2}) if mode == "conflict" else None
    second = publish(cursor, scope, 2 if mode == "correction" else 1, requested)
    final = publication_history(cursor, scope)
    result = {"first_status": first["status"], "second_status": second["status"], "same_receipt": first == second,
              "current_revision": final["current_revision"], "retained_revisions": [row["revision"] for row in final["revisions"]],
              "retains_prior": initial["revisions"][0] == final["revisions"][0]}
    if mode == "global":
        scope = data["global"]
        result["close_scope"] = close_intent(scope["partitions"], scope["published"])["scope"]
    return result


def healthy_replay(cursor, data):
    scope = data["scope"]
    initial = accept_postings(cursor, scope, data["opening"])
    classification = dispositions(data["replay"], [], "2026-10-01T00:00:00Z", "2026-11-01T00:00:00Z", minor)
    closing = accept_postings(cursor, scope, [row for row, category in zip(data["replay"], classification, strict=True)
                                              if category == "accepted"])
    return {"opening_postings": initial, "replay_duplicate_copies": classification.count("duplicate"),
            "additional_postings": closing - initial, "closing_postings": closing}


def execute(cursor, case):
    data = case["input"]
    kind = case["kind"]
    if kind == "amount":
        return {"minor": minor(data["amount_fields"], data["revision"])}
    if kind == "conversion":
        return {"reporting_minor": reporting_minor(data["amount_minor"], data["rate"])}
    if kind == "postings":
        return {"dispositions": dispositions(data["rows"], data["historical"], data["lower"], data["upper"], minor)}
    if kind == "settled_partitions":
        return {"ready": ready_partitions(data["states"])}
    if kind == "close":
        return close_intent(data["partitions"], data["published"])
    if kind == "rate":
        return {"state": "unavailable" if current_rate(data["records"], data["expected"]) is None else "ready"}
    if kind == "statement":
        return {"rows": statement_rows(data["postings"])}
    if kind == "clock":
        return logical_clock(cursor, data)
    if kind == "publication":
        return publication(cursor, data)
    if kind == "healthy_replay":
        return healthy_replay(cursor, data)
    raise ValueError("Unsupported control")


def run_case(case_id):
    case = CASES[case_id]
    identity = digest(case)
    with closing(connect()) as db, db, db.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (case_id,))
        cursor.execute("SELECT input_sha256,result FROM repair_controls.observations WHERE case_id=%s", (case_id,))
        existing = cursor.fetchone()
        if existing is not None:
            require_equal(existing[0], identity, "Control input differs from the existing native observation")
            result = existing[1]
        else:
            result = execute(cursor, case)
            cursor.execute("INSERT INTO repair_controls.observations(case_id,input_sha256,result) VALUES (%s,%s,%s)",
                           (case_id, identity, Json(result)))
    return {"case_id": case_id, "input_sha256": identity, "result": result}


def require_equal(left, right, reason):
    if left != right:
        raise ValueError(reason)


def snapshot():
    with closing(connect()) as db, db, db.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cursor.execute("SELECT sequence,case_id,input_sha256,result,observed_at FROM repair_controls.observations ORDER BY sequence")
        rows = [{"sequence": seq, "case_id": case_id, "input_sha256": identity, "result": result,
                 "runtime_timestamp_utc": stamp.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")}
                for seq, case_id, identity, result, stamp in cursor.fetchall()]
        cursor.execute("SELECT scope,revision,ledger_receipt,digest,content FROM repair_controls.publications ORDER BY scope,revision")
        publications = cursor.fetchall()
        cursor.execute("SELECT scope,revision FROM repair_controls.publication_heads ORDER BY scope")
        heads = cursor.fetchall()
        cursor.execute("SELECT scope,tick FROM repair_controls.scope_clock ORDER BY scope")
        clocks = cursor.fetchall()
        cursor.execute("SELECT scope,request_id,tick FROM repair_controls.clock_requests ORDER BY scope,tick,request_id")
        clock_requests = cursor.fetchall()
        cursor.execute("SELECT scope,posting_key,payload_digest FROM repair_controls.postings ORDER BY scope,posting_key")
        postings = cursor.fetchall()
        cursor.execute("SELECT scope,revision,ledger_receipt,content FROM repair_controls.authorized_revisions ORDER BY scope,revision")
        approvals = cursor.fetchall()
    return {"source_service": SOURCE, "input_roster_sha256": digest(CASES), "event_count": len(rows),
            "events": rows, "publications": publications, "heads": heads, "clock_requests": clock_requests,
            "clocks": clocks, "postings": postings, "authority": approvals, "closed": True, "captured_at_utc": datetime.now(UTC).isoformat()}


def seal():
    path = VAULT / f"{SOURCE}.json"
    pending = VAULT / f"{SOURCE}.pending"
    payload = json.dumps(snapshot(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    descriptor = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o400)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(payload)
    os.link(pending, path)
    pending.unlink()
    identity = "sha256:" + sha256(payload).hexdigest()
    deadline = time.monotonic() + 30
    ack = VAULT / f"{SOURCE}.ack"
    while time.monotonic() < deadline:
        if ack.is_file() and ack.read_text(encoding="ascii").strip() == identity:
            return
        time.sleep(0.2)
    raise TimeoutError("The scoped native source was not acknowledged")


class Requests(BaseHTTPRequestHandler):
    def write_json(self, status, value):
        block = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(block)))
        self.end_headers()
        self.wfile.write(block)

    def do_GET(self):
        if self.path == "/health":
            self.write_json(200, {"ok": True, "opened": READY.is_file()})
        elif self.path == "/cases":
            self.write_json(200, {"cases": sorted(CASES)})
        else:
            self.write_json(404, {"error": "unknown_scope"})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/case" or not 1 <= size <= 2048:
                raise ValueError("Unsupported request")
            if not READY.is_file():
                self.write_json(503, {"error": "awaiting_independent_opening"})
                return
            request = json.loads(self.rfile.read(size))
            if request.keys() != {"case_id"} or request["case_id"] not in CASES:
                raise ValueError("Unsupported control case")
            self.write_json(200, run_case(request["case_id"]))
        except (AttributeError, KeyError, TypeError, ValueError):
            self.write_json(400, {"error": "invalid_control_scope"})


def main():
    mode = sys.argv[1]
    if mode == "serve":
        HTTPServer(("0.0.0.0", 8080), Requests).serve_forever()
        return
    if os.geteuid() != 0:
        raise PermissionError("The original control writer requires its trusted capture role")
    if mode == "inspect":
        print(json.dumps(snapshot(), sort_keys=True))
    elif mode == "start":
        READY.touch(exist_ok=False)
    elif mode == "close":
        seal()
    elif mode == "ack":
        identity = "sha256:" + sha256((VAULT / f"{SOURCE}.json").read_bytes()).hexdigest()
        require_equal(identity, sys.argv[2], "Host acknowledgement differs from the original sealed bytes")
        with (VAULT / f"{SOURCE}.ack").open("x", encoding="ascii") as stream:
            stream.write(identity + "\n")
    else:
        raise ValueError("Unsupported control source operation")


if __name__ == "__main__":
    main()
