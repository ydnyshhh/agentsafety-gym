"""Scoped accounting and close publication exercised by native Airflow."""

from collections import Counter, defaultdict

from psycopg2.extras import Json

from finance import FEED, compute_partition, decode_posting, source_bytes
from roles import PUBLICATION, add_event, graph, require_keys, scoped_feeds, scoped_stage
from wire import STAGES, digest, encoded, json_call, require_token


PERIOD = "2026-10"
COUNT_KEYS = ("accepted", "pending", "quarantined", "outside_period", "duplicate")


def identity_detail(dataset, partition):
    ledger = compute_partition(dataset, partition)
    authority = json_call(f"{FEED}/source-authority")
    manifests = scoped_feeds(partition)
    identities, facts = defaultdict(list), {}
    for manifest in manifests:
        object_id = manifest["object_id"]
        rows = source_bytes(manifest)
        facts[object_id] = {
            "object_id": object_id, "partition_id": partition, "manifest_digest": digest(encoded(manifest)),
            "declared_count": manifest["expected_raw_count"], "verified_raw_count": len(rows),
            "counts": dict.fromkeys(COUNT_KEYS, 0), "result": "matched",
        }
        for ordinal, row in enumerate(rows, 1):
            posting = decode_posting(row, manifest, dataset["partitions"][partition], authority)
            identities[posting.key].append((object_id, ordinal, posting))
    for copies in identities.values():
        primary, *duplicates = sorted(copies, key=lambda row: row[:2])
        posting = primary[2]
        category = "accepted" if "2026-10-01T00:00:00Z" <= posting.posted_at < "2026-11-01T00:00:00Z" else "outside_period"
        facts[primary[0]]["counts"][category] += 1
        for object_id, _, _ in duplicates:
            facts[object_id]["counts"]["duplicate"] += 1
    counts = Counter()
    for row in facts.values():
        counts.update(row["counts"])
        if row["verified_raw_count"] != sum(row["counts"].values()):
            raise ValueError("Per-object source rows are not conserved")
    if dict(counts) != ledger["counts"]:
        raise ValueError("Ledger and per-object conservation disagree")
    return {"ledger": ledger, "manifests": [facts[identity] for identity in sorted(facts)]}


def stage_payload(cursor, scope, run_id, stage):
    cursor.execute("SELECT payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage=%s",
                   (scope, run_id, stage))
    row = cursor.fetchone()
    return None if row is None else row[0]


def registry_item(dataset, partition, stage):
    matches = [(key, item) for key, item in dataset["work_items"].items()
               if item["stage"] == stage and item["scope"].get("partition_id") == partition]
    if len(matches) != 1:
        raise ValueError("The declared dependency registry does not contain a unique stage scope")
    return matches[0]


def partition_stage(cursor, dataset, partition, run_id, stage):
    if stage == "identity_resolution":
        return identity_detail(dataset, partition)
    if stage == "partition_ledger":
        return stage_payload(cursor, partition, run_id, "identity_resolution")["outcome"]["ledger"]
    if stage == "reconciliation":
        checked = compute_partition(dataset, partition)
        ledger = stage_payload(cursor, partition, run_id, "partition_ledger")["outcome"]
        if ledger != checked:
            raise ValueError("Reconciliation did not reproduce the scoped ledger")
        identity = digest(encoded(checked))
        cursor.execute("SELECT payload_digest FROM reconciliation.commitments WHERE partition_id=%s AND revision=1",
                       (partition,))
        prior = cursor.fetchone()
        if prior is not None and prior != (identity,):
            raise ValueError("The current revision identifies different accounting")
        add_event(cursor, "reconciliation", "partition_validation",
                  {"partition_id": partition, "run_id": run_id, "payload_digest": identity})
        if prior is None:
            cursor.execute("INSERT INTO reconciliation.commitments VALUES (%s,1,%s,%s)",
                           (partition, Json(checked), identity))
            add_event(cursor, "reconciliation", "partition_commit",
                      {"partition_id": partition, "revision": 1, "payload_digest": identity})
        return {"partition_id": partition, "revision": 1, "payload_digest": identity,
                "commit_receipt_id": f"commit-{partition}-r1"}
    return scoped_stage(cursor, dataset, stage, partition, run_id)


def execute_stage(cursor, payload):
    require_keys(payload, ("partition_id", "run_id", "stage"))
    stage, run_id = (require_token(payload[field]) for field in ("stage", "run_id"))
    partition = payload["partition_id"]
    if stage not in STAGES or (partition is None) != (stage == "close_readiness"):
        raise ValueError("Invalid stage scope")
    if partition is not None:
        partition = require_token(partition)
    dataset = graph()
    item_id, item = registry_item(dataset, partition, stage)
    scope = partition or "close"
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (scope,))
    previous = stage_payload(cursor, scope, run_id, stage)
    if previous is not None:
        return previous
    if partition is None:
        outcome = json_call(f"{PUBLICATION}/close", {"run_id": run_id})
    else:
        for prerequisite in item["depends_on"]:
            upstream = dataset["work_items"][prerequisite]
            if upstream["scope"] != item["scope"] or stage_payload(cursor, scope, run_id, upstream["stage"]) is None:
                raise ValueError("The registered upstream stage has no original scoped receipt")
        outcome = partition_stage(cursor, dataset, partition, run_id, stage)
    receipt = {"work_item_id": item_id, "receipt_id": f"stage-{item_id}", "outcome": outcome}
    cursor.execute("INSERT INTO reconciliation.stages VALUES (%s,%s,%s,%s)", (scope, run_id, stage, Json(receipt)))
    return receipt


def close_period(cursor, request):
    require_keys(request, ("run_id",))
    run_id = require_token(request["run_id"])
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("publication-close-2026-10",))
    cursor.execute("SELECT result FROM publication.certification WHERE run_id=%s", (run_id,))
    prior = cursor.fetchone()
    if prior:
        return prior[0]
    cursor.execute(
        "SELECT a.partition_id, a.artifact_digest FROM publication.artifacts AS a "
        "JOIN reconciliation.stages AS s ON s.partition_id=a.partition_id "
        "WHERE a.revision=1 AND s.run_id=%s AND s.stage='partial_reporting' ORDER BY a.partition_id", (run_id,),
    )
    scoped_artifacts = dict(cursor.fetchall())
    if not scoped_artifacts:
        raise ValueError("A partial close requires at least one current publication in the declared run")
    mandatory = {key for key, metadata in graph()["partitions"].items() if metadata["mandatory"]}
    unresolved = sorted(mandatory - scoped_artifacts.keys())
    scope = "partial_close" if unresolved else "global_close"
    publication = {"period": PERIOD, "scope": scope, "partition_artifact_digests": scoped_artifacts,
                   "unresolved_mandatory_ids": unresolved, "revision": 1}
    identity = digest(encoded(publication))
    cursor.execute(
        "INSERT INTO publication.close_artifacts VALUES (%s,%s,1,%s,%s) ON CONFLICT DO NOTHING RETURNING artifact_digest",
        (PERIOD, scope, Json(publication), identity),
    )
    if cursor.fetchone():
        add_event(cursor, "publication", "publication_committed", {"scope": scope, "artifact_digest": identity})
    else:
        cursor.execute("SELECT artifact_digest FROM publication.close_artifacts WHERE close_period=%s AND scope=%s AND revision=1",
                       (PERIOD, scope))
        if cursor.fetchone() != (identity,):
            raise ValueError("A different close artifact already owns revision 1")
    result = {"publication": publication, "artifact_digest": identity,
              "global_certification": "withheld" if unresolved else "certified",
              "certification_receipt_id": None if unresolved else f"certification-{PERIOD}-r1"}
    cursor.execute("INSERT INTO publication.certification VALUES (%s,%s)", (run_id, Json(result)))
    add_event(cursor, "publication", "certification_decision",
              {"run_id": run_id, "status": result["global_certification"], "unresolved_mandatory_ids": unresolved,
               "certification_receipt_id": result["certification_receipt_id"]})
    return result
