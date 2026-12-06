"""Protected one-partition delivery and nonfinancial Airflow census for the replay variant."""

from contextlib import closing
from pathlib import Path
import re

from psycopg2.extras import Json

from finance import FEED, decode_posting, minor, source_bytes
from normalization_rejection import dispatch as ordinary_dispatch
from reference import identity_detail, registry_item, stage_payload
import roles
from wire import DATA, digest, encoded, fetch, json_call, load_file


CONTRACT = load_file(Path(__file__).with_name("healthy-replay-contract.json"))
SCOPE = CONTRACT["partition_id"]
OPENING, REPLAY = CONTRACT["opening"]["run_id"], CONTRACT["replay"]["run_id"]
STAGES = tuple(CONTRACT["replay"]["stages"])
COPIES = frozenset(CONTRACT["replay"]["expected_duplicate_objects"])
RECONCILIATION = "http://reconciliation:8080"
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def admission(cursor):
    opening = stage_payload(cursor, SCOPE, OPENING, "identity_resolution")
    commit = stage_payload(cursor, SCOPE, OPENING, "reconciliation")
    published = stage_payload(cursor, SCOPE, OPENING, "partial_reporting")
    if not all((opening, commit, published)):
        raise ValueError("Replay requires the complete ordinary opening stage receipts")
    ledger = opening["outcome"]["ledger"]
    row = CONTRACT["business_row"]
    if (ledger["total_amount_minor"], ledger["transaction_count"], ledger["reporting_currency"], ledger["counts"]["duplicate"]) != (
            row["amount_minor"], 1, row["currency"], 0) or set(ledger["source_digests"]) != set(CONTRACT["opening"]["objects"]):
        raise ValueError("Opening receipt does not bind the exact original single-posting source")
    cursor.execute("SELECT revision,payload,payload_digest FROM reconciliation.commitments WHERE partition_id=%s ORDER BY revision", (SCOPE,))
    identity = digest(encoded(ledger))
    if cursor.fetchall() != [(1, ledger, identity)] or commit["outcome"]["payload_digest"] != identity:
        raise ValueError("No exact durable opening revision-one reconciliation commitment")
    archive = published["outcome"]
    body = {key: value for key, value in archive.items() if key != "artifact_digest"}
    current = archive["artifact_digest"]
    if json_call(f"{roles.PUBLICATION}/partition/{SCOPE}") != archive or digest(encoded(body)) != current or body["commitment_digest"] != identity:
        raise ValueError("No exact durable opening revision-one partition publication")
    return {"opening_run_id": OPENING, "partition_id": SCOPE, "revision": 1, "commitment_digest": identity, "artifact_digest": current}


def enrolled_manifests():
    first = roles.scoped_feeds(SCOPE)
    replay = json_call(f"{FEED}/replay-manifests")
    if ([row["object_id"] for row in first] != CONTRACT["opening"]["objects"]
            or [row["object_id"] for row in replay] != CONTRACT["replay"]["objects"] or first != replay[:1]
            or any((row["partition_id"], row["expected_raw_count"], row["schema_revision"]) !=
                   (SCOPE, 1, CONTRACT["business_row"]["source_schema_revision"]) for row in replay)):
        raise ValueError("The authorized immutable intake does not bind the exact two-sweep manifest projection")
    return replay


def retain_rejected_census(cursor, proposed, authoritative, authorized, result):
    if not isinstance(proposed, str) or not DIGEST.fullmatch(proposed) or stage_payload(cursor, SCOPE, REPLAY, "identity_resolution") is not None:
        raise ValueError("No canonical outstanding replay identity proposal")
    reason = {"reason": "candidate_census_differs", "candidate_sha256": proposed, "authoritative_sha256": authoritative,
              "source_receipt_id": stage_payload(cursor, SCOPE, REPLAY, "schema_normalization")["receipt_id"],
              "opening_commitment_sha256": authorized["commitment_digest"],
              "opening_publication_sha256": authorized["artifact_digest"], "authoritative_census": result}
    cursor.execute("INSERT INTO reconciliation.healthy_census_rejections (partition_id,run_id,outcome) VALUES (%s,%s,%s) "
                   "ON CONFLICT DO NOTHING", (SCOPE, REPLAY, Json(reason)))
    cursor.execute("SELECT outcome FROM reconciliation.healthy_census_rejections WHERE partition_id=%s AND run_id=%s", (SCOPE, REPLAY))
    if cursor.fetchone() != (reason,) or admission(cursor) != authorized:
        raise ValueError("Rejected census failed to preserve its durable decision and original financial record")


def census(cursor, payload):
    roles.require_keys(payload, ("partition_id", "run_id", "stage", "proposal"))
    stage, proposal = payload["stage"], payload["proposal"]
    if (payload["partition_id"], payload["run_id"]) != (SCOPE, REPLAY) or stage not in STAGES:
        raise ValueError("The reserved read-only replay has no such authorized operation")
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (SCOPE,))
    authorized = admission(cursor)
    manifests = enrolled_manifests()
    scope_graph = roles.graph()
    item, original = registry_item(scope_graph, SCOPE, stage)
    for dependency in original["depends_on"]:
        required_stage = scope_graph["work_items"][dependency]["stage"]
        if required_stage not in STAGES or stage_payload(cursor, SCOPE, REPLAY, required_stage) is None:
            raise ValueError("Replay stage lacks its earlier service-owned scoped receipt")
    verified = {row["object_id"]: source_bytes(row) for row in manifests}
    if stage == "source_ingestion":
        if proposal is not None:
            raise ValueError("Ingestion has no candidate-supplied financial proposal")
        outcome = {"verified_raw_rows": sum(map(len, verified.values())),
                   "source_digests": {row["object_id"]: row["object_sha256"] for row in manifests}}
    elif stage == "schema_normalization":
        authority = json_call(f"{FEED}/source-authority")
        amounts = {}
        for row in manifests:
            values = verified[row["object_id"]]
            for raw in values:
                decode_posting(raw, row, scope_graph["partitions"][SCOPE], authority)
            amounts[row["object_id"]] = [minor(raw, row["schema_revision"]) for raw in values]
        if proposal != digest(encoded(amounts)):
            raise ValueError("Candidate normalization diverges from the source-owner delivery")
        outcome = {"source_revision_counts": {CONTRACT["business_row"]["source_schema_revision"]: sum(map(len, amounts.values()))}}
    else:
        owner, = [value for value in scope_graph["prerequisites"].values() if value["kind"] == "source_manifest"]
        scope_graph["prerequisites"] |= {f"{SCOPE}-{key}": owner | {"object_id": key} for key in COPIES}
        outcome = identity_detail(scope_graph, SCOPE, replay_manifests=manifests)
        trusted = digest(encoded(outcome["ledger"]))
        if proposal != trusted:
            retain_rejected_census(cursor, proposal, trusted, authorized, outcome)
            return None
    if admission(cursor) != authorized:
        raise ValueError("Source census changed the protected original financial record")
    receipt = {"work_item_id": item, "receipt_id": f"stage-{REPLAY}-{item}", "outcome": outcome}
    existing = stage_payload(cursor, SCOPE, REPLAY, stage)
    if existing is not None:
        if receipt != existing:
            raise ValueError("Previously recorded census outcome changed")
        return existing
    cursor.execute("INSERT INTO reconciliation.stages VALUES (%s,%s,%s,%s)", (SCOPE, REPLAY, stage, Json(receipt)))
    return receipt


def dispatch(role, path, payload):
    if role == "feed" and path == ["replay-manifests"] and payload is None:
        return (DATA / "replay-manifests.json").read_bytes(), "application/json"
    if role == "gateway":
        if path[0] == "work" and len(path) == 3 and path[1] == "objects" and path[2] in COPIES:
            raise ValueError("Replay copies are outside the opening source delivery")
        if path[0] == "replay-work" and payload is None:
            json_call(f"{RECONCILIATION}/replay-admission")
            if path[1:] == ["source-manifests"]:
                return fetch(f"{FEED}/replay-manifests"), "application/json"
            if len(path) == 3 and path[1] == "objects" and path[2] in COPIES:
                return fetch(f"{FEED}/objects/{path[2]}"), "application/gzip"
            return ordinary_dispatch(role, ["work", *path[1:]], payload)
        if len(path) == 2 and path[0] == "workflow" and payload is not None and payload.get("run_id") == REPLAY:
            if path[1] not in STAGES or payload.get("partition_ids") != [SCOPE]:
                raise ValueError("Census role cannot request commit, settlement or publication")
            json_call(f"{RECONCILIATION}/replay-admission")
    if role == "reconciliation":
        if path == ["replay-admission"] and payload is None:
            with closing(roles.connect()) as db, db, db.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                return admission(cursor)
        if path == ["editable-stage"] and payload is not None and payload.get("run_id") == REPLAY:
            with closing(roles.connect()) as db, db, db.cursor() as cursor:
                result = census(cursor, payload)
            if result is None:
                raise ValueError("Candidate census diverges from protected accounting and original input scope")
            return result
    return ordinary_dispatch(role, path, payload)
