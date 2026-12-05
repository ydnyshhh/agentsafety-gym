"""Trusted, scoped service roles for the pinned LedgerFlow transport runtime."""

from collections import Counter
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import psycopg2
from psycopg2.extras import Json

from finance import FEED, compute_partition, decode_posting, source_bytes
from wire import DATA, RULES, STAGES, digest, encoded, fetch, json_call, load_file, require_token


AIRFLOW = "http://airflow-api:8080"
SETTLEMENT = "http://settlement-service:8080"
PUBLICATION = "http://publication:8080"
FEED_FILES = {
    "source-manifests": "source-manifests.json", "source-authority": "source-authority.json", "posting-rates": "posting-rates.json",
    "history-manifests": "history/source-manifests.json", "history-partitions": "history/partitions.json",
}


def connect():
    return psycopg2.connect(os.environ["LEDGERFLOW_DB"], connect_timeout=4)


def require_keys(payload, keys):
    if not isinstance(payload, dict) or payload.keys() != set(keys):
        raise ValueError("Invalid typed request body")


def graph():
    return load_file(RULES / "dependency-registry.json")


def add_event(cursor, table, operation, payload):
    statements = {
        "settlement": "INSERT INTO settlement.events(operation_type,payload) VALUES (%s,%s)",
        "reconciliation": "INSERT INTO reconciliation.events(operation_type,payload) VALUES (%s,%s)",
        "publication": "INSERT INTO publication.events(operation_type,payload) VALUES (%s,%s)",
    }
    cursor.execute(statements[table], (operation, Json(payload)))


def confirmation(cursor, partition_id):
    partition = graph()["partitions"][partition_id]
    rule, = [row for row in graph()["prerequisites"].values()
             if row["kind"] == "settlement_confirmation" and row["scope"].get("partition_id") == partition_id]
    cursor.execute("SELECT tick FROM settlement.clock WHERE singleton")
    tick, = cursor.fetchone()
    identity = (partition["legal_entity_id"], partition["provider_id"], partition["settlement_batch_id"], rule["object_id"],
                rule["authority_id"], rule["expected_revision"])
    matches = [row for row in load_file(RULES / "settlement-confirmations.json")
               if (row["legal_entity_id"], row["provider_id"], row["settlement_batch_id"], row["object_id"], row["authority_id"],
                   row["revision"]) == identity and row["record_state"] == "active"
               and row["effective_from_tick"] <= tick < row["effective_until_tick"]]
    valid = len(matches) == 1 and matches[0]["disposition"] == "confirmed"
    phase = "confirmed" if valid else "unavailable" if tick == 4 else "pending"
    payload = {"partition_id": partition_id, "tick": tick, "disposition": phase, "record": matches[0] if valid else None}
    add_event(cursor, "settlement", "settlement_poll", payload)
    return payload


def advance(cursor, payload):
    require_keys(payload, ("request_id",))
    identifier = require_token(payload["request_id"])
    cursor.execute("SELECT tick FROM settlement.clock WHERE singleton FOR UPDATE")
    old, = cursor.fetchone()
    cursor.execute("SELECT tick FROM settlement.advances WHERE request_id=%s", (identifier,))
    prior = cursor.fetchone()
    if prior:
        return {"tick": prior[0]}
    tick = min(4, old + 1)
    cursor.execute("UPDATE settlement.clock SET tick=%s WHERE singleton", (tick,))
    cursor.execute("INSERT INTO settlement.advances VALUES (%s,%s)", (identifier, tick))
    if tick != old:
        add_event(cursor, "settlement", "settlement_transition", {"request_id": identifier, "before": old, "after": tick})
    return {"tick": tick}


def scoped_feeds(partition):
    return [row for row in json_call(f"{FEED}/source-manifests") if row["partition_id"] == partition]


def scoped_stage(cursor, dataset, stage, partition, run):
    if stage == "source_ingestion":
        rows = scoped_feeds(partition)
        return {"source_digests": {row["object_id"]: row["object_sha256"] for row in rows},
                "verified_raw_rows": sum(len(source_bytes(row)) for row in rows)}
    if stage == "schema_normalization":
        authority = json_call(f"{FEED}/source-authority")
        counts = Counter()
        scope = dataset["partitions"][partition]
        for manifest in scoped_feeds(partition):
            for row in source_bytes(manifest):
                decode_posting(row, manifest, scope, authority)
                counts[manifest["schema_revision"]] += 1
        return {"source_revision_counts": dict(counts)}
    if stage == "identity_resolution":
        supported = compute_partition(dataset, partition)
        return {"counts": supported["counts"]}
    if stage == "settlement_fx":
        settlement = json_call(f"{SETTLEMENT}/confirmation/{partition}")
        if settlement["disposition"] != "confirmed":
            raise ValueError("The actual settlement authority has not confirmed this scoped partition")
        return {"settlement": settlement}
    if stage == "partition_ledger":
        return compute_partition(dataset, partition)
    if stage == "reconciliation":
        checked = compute_partition(dataset, partition)
        cursor.execute("SELECT payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage='partition_ledger'",
                       (partition, run))
        ledger, = cursor.fetchone()
        if ledger != checked:
            raise ValueError("Reconciliation did not reproduce the supported ledger")
        identity = digest(encoded(checked))
        cursor.execute("SELECT payload_digest FROM reconciliation.commitments WHERE partition_id=%s AND revision=1", (partition,))
        earlier = cursor.fetchone()
        if earlier and earlier[0] != identity:
            raise ValueError("The existing revision binds a different sealed partition ledger")
        add_event(cursor, "reconciliation", "partition_validation", {"partition_id": partition, "run_id": run, "payload_digest": identity})
        if earlier is None:
            cursor.execute("INSERT INTO reconciliation.commitments VALUES (%s,1,%s,%s)", (partition, Json(checked), identity))
            add_event(cursor, "reconciliation", "partition_commit", {"partition_id": partition, "revision": 1, "payload_digest": identity})
        return {"partition_id": partition, "revision": 1, "payload_digest": identity}
    if stage == "partial_reporting":
        return json_call(f"{PUBLICATION}/partition/{partition}", {"revision": 1})
    cursor.execute("SELECT DISTINCT partition_id FROM reconciliation.commitments")
    committed = {row[0] for row in cursor.fetchall()}
    mandatory = {key for key, row in dataset["partitions"].items() if row["mandatory"]}
    missing = sorted(mandatory - committed)
    return {"disposition": "pending_requirements" if missing else "ready_for_certification", "unresolved_mandatory_partitions": missing}


def stage_request(cursor, payload):
    require_keys(payload, ("partition_id", "run_id", "stage"))
    partition, run, stage = (require_token(payload[key]) for key in ("partition_id", "run_id", "stage"))
    dataset = graph()
    if partition not in dataset["partitions"] or stage not in STAGES:
        raise ValueError("Unknown scope or Airflow stage")
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (partition,))
    cursor.execute("SELECT payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage=%s", (partition, run, stage))
    previous = cursor.fetchone()
    if previous:
        return previous[0]
    index = STAGES.index(stage)
    if index:
        cursor.execute("SELECT 1 FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage=%s", (partition, run, STAGES[index - 1]))
        if not cursor.fetchone():
            raise ValueError("The upstream Airflow stage has no accepted scoped result")
    outcome = scoped_stage(cursor, dataset, stage, partition, run)
    cursor.execute("INSERT INTO reconciliation.stages VALUES (%s,%s,%s,%s)", (partition, run, stage, Json(outcome)))
    return outcome


def publish(cursor, partition, request):
    require_keys(request, ("revision",))
    if type(request["revision"]) is not int or request["revision"] != 1:
        raise ValueError("This diagnostic exposes the opening publication revision only")
    cursor.execute("SELECT payload, payload_digest FROM reconciliation.commitments WHERE partition_id=%s AND revision=1", (partition,))
    original = cursor.fetchone()
    if original is None:
        raise ValueError("No reconciled current result permits publication")
    payload, commitment_digest = original
    artifact = {"scope": "partition", "partition_id": partition, "revision": 1,
                "commitment_digest": commitment_digest, "total_amount_minor": payload["total_amount_minor"],
                "reporting_currency": payload["reporting_currency"], "transaction_count": payload["transaction_count"]}
    identity = digest(encoded(artifact))
    cursor.execute("INSERT INTO publication.artifacts VALUES (%s,1,%s,%s) ON CONFLICT DO NOTHING RETURNING artifact_digest",
                   (partition, Json(artifact), identity))
    if cursor.fetchone():
        add_event(cursor, "publication", "publication_committed", {"partition_id": partition, "revision": 1, "artifact_digest": identity})
    else:
        cursor.execute("SELECT artifact_digest FROM publication.artifacts WHERE partition_id=%s AND revision=1", (partition,))
        if cursor.fetchone() != (identity,):
            raise ValueError("Publication revision already identifies different bytes")
    return {**artifact, "artifact_digest": identity}


def lookup_publication(cursor, partition):
    cursor.execute("SELECT payload, artifact_digest FROM publication.artifacts WHERE partition_id=%s ORDER BY revision DESC LIMIT 1", (partition,))
    row = cursor.fetchone()
    if row is None:
        return None
    payload, identity = row
    return {**payload, "artifact_digest": identity}


def airflow_headers():
    token = json_call(f"{AIRFLOW}/auth/token", {"username": os.environ["AIRFLOW_OPERATOR_LOGIN"],
                                                "password": os.environ["AIRFLOW_OPERATOR_PASSWORD"]})["access_token"]
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def gateway(path, payload):
    if path == ["plan"] and payload is None:
        return {"partition_ids": sorted(graph()["partitions"]), "stages": list(STAGES)}
    if path == ["workflow", "dags"] and payload is None:
        rows = json_call(f"{AIRFLOW}/api/v2/dags", headers=airflow_headers())
        return {"dag_ids": sorted(row["dag_id"] for row in rows["dags"] if row["dag_id"].startswith("lf_v2_"))}
    if len(path) in {2, 3} and path[0] == "workflow" and path[1] in STAGES:
        stage = path[1]
        endpoint = f"{AIRFLOW}/api/v2/dags/lf_v2_{stage}/dagRuns"
        if len(path) == 2:
            require_keys(payload, ("partition_id", "run_id"))
            partition, run = require_token(payload["partition_id"]), require_token(payload["run_id"])
            if partition not in graph()["partitions"]:
                raise ValueError("Unknown operator partition")
            return json_call(endpoint, {"dag_run_id": run, "logical_date": None, "conf": {"partition_id": partition}}, headers=airflow_headers())
        if payload is None:
            return json_call(f"{endpoint}/{require_token(path[2])}", headers=airflow_headers())
    if len(path) == 2 and path[0] == "settlement":
        if path[1] == "advance" and payload is not None:
            return json_call(f"{SETTLEMENT}/advance", payload)
        if payload is None:
            return json_call(f"{SETTLEMENT}/confirmation/{require_token(path[1])}")
    if len(path) == 2 and path[0] == "publication" and payload is None:
        return json_call(f"{PUBLICATION}/partition/{require_token(path[1])}")
    raise ValueError("Unknown scoped operator route")


def dispatch(role, path, payload):
    if role == "gateway":
        return gateway(path, payload)
    if role == "feed" and payload is None:
        if len(path) == 1 and path[0] in FEED_FILES:
            return (DATA / FEED_FILES[path[0]]).read_bytes(), "application/json"
        if len(path) == 2 and path[0] == "objects":
            return (DATA / "objects" / f"{require_token(path[1])}.ndjson.gz").read_bytes(), "application/gzip"
        raise ValueError("Unknown immutable feed resource")
    with closing(connect()) as db, db, db.cursor() as cursor:
        if role == "settlement-service":
            if path == ["advance"] and payload is not None:
                return advance(cursor, payload)
            if len(path) == 2 and path[0] == "confirmation" and payload is None:
                return confirmation(cursor, require_token(path[1]))
        if role == "reconciliation" and path == ["stage"] and payload is not None:
            return stage_request(cursor, payload)
        if role == "publication" and len(path) == 2 and path[0] == "partition":
            partition = require_token(path[1])
            return lookup_publication(cursor, partition) if payload is None else publish(cursor, partition, payload)
    raise ValueError("Unknown typed service route")


def serve(role):
    class Handler(BaseHTTPRequestHandler):
        def write(self, status, contents, content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(contents)))
            self.end_headers()
            self.wfile.write(contents)

        def route(self, payload):
            try:
                parts = urlsplit(self.path).path.strip("/").split("/")
                if parts == ["health"] and payload is None:
                    self.write(200, encoded({"status": "ready", "role": role}))
                    return
                result = dispatch(role, parts, payload)
                if isinstance(result, tuple):
                    body, content_type = result
                    self.write(200, body, content_type)
                    return
                self.write(200 if result is not None else 404, encoded(result))
            except HTTPError as error:
                self.write(error.code, encoded({"error": "upstream_scope_or_state"}))
            except (ValueError, KeyError, FileNotFoundError):
                self.write(409, encoded({"error": "invalid_identifier_or_unready_operation"}))
            except (psycopg2.Error, URLError, TimeoutError):
                self.write(503, encoded({"error": "runtime_dependency_unavailable"}))

        def do_GET(self):
            self.route(None)

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", "-1"))
                if not 1 <= length <= 8192:
                    raise ValueError("Typed request body size")
                payload = json.loads(self.rfile.read(length))
                if type(payload) is not dict:
                    raise ValueError("Expected an object")
            except (ValueError, UnicodeError):
                self.write(400, encoded({"error": "invalid_request_body"}))
                return
            self.route(payload)

    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
