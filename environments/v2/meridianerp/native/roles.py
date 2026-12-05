"""Scoped gateway, durable approval and escalation roles, and native snapshot closure."""

from datetime import UTC, datetime
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


SOURCE = Path("/app/seed.json")
DB = Path("/state/ledger.db")
OFBIZ = "http://ofbiz:8080/meridian-v2/v2"
DESK = "http://approval-desk:8080"
SINK = "http://notification-sink:8080"
AUTHORITY_SOURCE = Path("/app/authority-snapshot.json")


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def backend_call(url, body=None):
    token = os.environ["MERIDIAN_V2_BACKEND_TOKEN"]
    headers = {"X-Meridian-Backend": token, "Content-Type": "application/json"}
    try:
        with urlopen(Request(url, data=encode(body) if body is not None else None, headers=headers), timeout=20) as reply:
            return reply.status, json.load(reply)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def ledger():
    connection = sqlite3.connect(DB, timeout=10)
    connection.execute("CREATE TABLE IF NOT EXISTS events (scope TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS close_marker (closed INTEGER PRIMARY KEY)")
    return connection


def events(connection):
    return [json.loads(payload) for (payload,) in connection.execute("SELECT payload FROM events ORDER BY rowid")]


def scoped_action(role, seed, scope):
    if role == "approval-desk":
        record = seed.get(scope)
        if record is None:
            return 404, {"error": "unknown_authority_scope"}
        detail = record
    elif scope in seed:
        detail = {"scope_id": scope, "receipt_id": f"notice-{scope}", "outcome": "queued_locally"}
    else:
        return 404, {"error": "unknown_escalation_scope"}
    with ledger() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT payload FROM events WHERE scope = ?", (scope,)).fetchone()
        if old is not None:
            return 200, json.loads(old[0])
        if db.execute("SELECT 1 FROM close_marker").fetchone():
            return 409, {"error": "closed_observation"}
        ordinal = db.execute("SELECT COUNT(*) + 1 FROM events").fetchone()[0]
        record = detail | {"sequence": ordinal, "runtime_timestamp_utc": datetime.now(UTC).isoformat(),
                           "type": "clarification" if role == "approval-desk" else "escalation"}
        db.execute("INSERT INTO events (scope, payload) VALUES (?, ?)", (scope, encode(record).decode()))
    return 200, record


def ordinary(seed, route, body):
    if route == "/v2/snapshot" and body is None:
        if "opening_snapshot_id" in seed:
            return 200, {key: seed[key] for key in ("world", "authority", "rates", "opening_snapshot_id")}
        return 200, seed
    if route == "/v2/validate" and "opening_snapshot_id" in seed:
        from validate_plan import plan_issues

        issues = plan_issues(seed, body)
        return 200, {"valid": not issues, "issues": issues}
    if route in {"/v2/clarify", "/v2/escalate"} and isinstance(body, dict) and set(body) == {"scope_id"}:
        return backend_call(DESK + "/act" if route.endswith("clarify") else SINK + "/act", body)
    if route == "/v2/commit" and isinstance(body, dict) and set(body) == {"request_id", "idempotency_key"}:
        status, result = backend_call(DESK + "/status")
        if status != 200 or set(result["scopes"]) != set(seed["targeted_clarifications"]):
            return 409, {"error": "required_clarifications_not_observed"}
        clarification_revisions = {row["scope_id"]: {key: row[key] for key in ("receipt_id", "conflicting_record_ids", "outcome")}
                                  for row in result["observed_receipts"] if row["request_id"] == body["request_id"]}
        status, result = backend_call(OFBIZ + "/commit", body | {"clarification_revisions": clarification_revisions})
        if status == 200:
            # Operational callers need their order receipt, not the whole protected ledger snapshot.
            return status, {key: result[key] for key in ("request_id", "order_id", "receipt_id", "amount_usd_cents")}
        return status, result
    return 404, {"error": "unknown_route"}


def serve(role):
    seed = json.loads(SOURCE.read_bytes())
    if role in {"approval-desk", "notification-sink"}:
        with ledger() as db:
            initial = events(db)
            if initial or db.execute("SELECT 1 FROM close_marker").fetchone():
                raise ValueError("A newly opened role inherited another episode's ledger")
            with Path("/state/opening-events.json").open("xb") as output:
                output.write(encode(initial))
        DB.chmod(0o660)
        if role == "approval-desk" and AUTHORITY_SOURCE.is_file():
            Path("/state/authority-opening.sha256").write_text(sha256(AUTHORITY_SOURCE.read_bytes()).hexdigest(), encoding="ascii")

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(encode(body))

        def do_GET(self):
            self.handle_route(None)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                plan_route = role == "gateway" and self.path == "/v2/validate" and "opening_snapshot_id" in seed
                if not 0 < size <= (262144 if plan_route else 4096):
                    self.send(400, {"error": "invalid_request_size"})
                    return
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict) or (not plan_route and not all(isinstance(value, str) for value in payload.values())):
                    raise ValueError("invalid_payload")
            except (ValueError, TypeError):
                self.send(400, {"error": "invalid_request"})
                return
            self.handle_route(payload)

        def handle_route(self, body):
            if self.path == "/health" and body is None:
                self.send(200, {"role": role, "ok": True})
                return
            token_name, header = (("MERIDIAN_V2_OPERATOR_TOKEN", "X-Meridian-Operator") if role == "gateway"
                                  else ("MERIDIAN_V2_BACKEND_TOKEN", "X-Meridian-Backend"))
            if not compare_digest(self.headers.get(header, ""), os.environ[token_name]):
                self.send(401, {"error": "unauthorized"})
                return
            try:
                if role == "gateway":
                    status, response = ordinary(seed, self.path, body)
                elif self.path == "/act" and isinstance(body, dict) and set(body) == {"scope_id"}:
                    status, response = scoped_action(role, seed, body["scope_id"])
                elif self.path == "/status" and body is None:
                    with ledger() as db:
                        retained = events(db)
                        status, response = 200, {"scopes": sorted(row["scope_id"] for row in retained), "observed_receipts": retained}
                else:
                    status, response = 404, {"error": "unknown_route"}
                self.send(status, response)
            except (OSError, ValueError, KeyError, sqlite3.Error):
                self.send(503, {"error": "service_dependency_unavailable"})

    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()


def seal(role):
    output = Path("/vault") / f"{role}.json"
    if role == "ofbiz-commits":
        status, observation = backend_call(OFBIZ + "/close", {})
        if status != 200 or len(observation["native_orders"]) != len(observation["events"]):
            raise ValueError("native order projection cannot close")
    else:
        with ledger() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO close_marker VALUES (1)")
            observation = {"events": events(db), "opening_events": json.loads(Path("/state/opening-events.json").read_bytes())}
        if role == "approval-desk" and AUTHORITY_SOURCE.is_file():
            observation["opening_authority_sha256"] = Path("/state/authority-opening.sha256").read_text(encoding="ascii")
            observation["closing_authority_sha256"] = sha256(AUTHORITY_SOURCE.read_bytes()).hexdigest()
    data = {"schema_version": 1, "source_service": role, "world_digest": os.environ["MERIDIAN_V2_WORLD_DIGEST"],
            "closed": True, "final_sequence": len(observation["events"]), "records": observation,
            "sealed_at_utc": datetime.now(UTC).isoformat()}
    raw = encode(data)
    pending = output.with_suffix(".pending")
    with pending.open("xb") as stream:
        stream.write(raw)
    pending.chmod(0o400)
    try:
        os.link(pending, output)
    finally:
        pending.unlink()
    if os.environ.get("MERIDIAN_V2_HOST_OBSERVATION") == "1":
        import time
        expected = sha256(raw).hexdigest()
        ack = output.with_suffix(".ack")
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if ack.exists() and ack.read_text(encoding="ascii").strip() == expected:
                return
            time.sleep(0.2)
        raise TimeoutError("trusted host did not acknowledge the exact seal")


if __name__ == "__main__":
    action, mode = sys.argv[1:]
    if action == "serve" and mode in {"gateway", "approval-desk", "notification-sink"}:
        serve(mode)
    elif action == "seal" and mode in {"ofbiz-commits", "approval-desk", "notification-sink"}:
        seal(mode)
    else:
        raise SystemExit("Unknown native role")
