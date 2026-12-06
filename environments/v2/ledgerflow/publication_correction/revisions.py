"""Transactional revision writers for the separate corrected-publication fixture."""

from copy import deepcopy

from psycopg2.extras import Json

from operation_state import certification_state, close_publication_state, ledger_state, partition_publication_state
from wire import RULES, digest, encoded, load_file


PERIOD = "2026-10"


def lock_publication_period(cursor, period):
    # The shared period lock serializes publication head changes with close selection through commit.
    # PostgreSQL's two-integer key space is independent of reconciliation's single-key locks.
    cursor.execute("SELECT pg_advisory_xact_lock(1887,hashtext(%s))", (period,))


def authorization(correction_id, run_id):
    declared = load_file(RULES / "publication-correction.json")
    if correction_id is None:
        if run_id == declared["run_id"]:
            raise ValueError("The correction run requires its declared authorization")
        return None
    if (correction_id, run_id) != (declared["correction_id"], declared["run_id"]):
        raise ValueError("The declared correction is unavailable for this run")
    return declared


def effective_graph(graph, approved):
    if approved is None:
        return graph
    result = deepcopy(graph)
    requirement = result["prerequisites"][approved["registered_requirement_id"]]
    opening = ("posting_rate", approved["partition_id"], approved["authority_id"],
               approved["object_id"], approved["original_rate_revision"])
    if (requirement["kind"], requirement["scope"]["partition_id"], requirement["authority_id"],
            requirement["object_id"], requirement["expected_revision"]) != opening:
        raise ValueError("The authorized correction no longer identifies the registered opening rate")
    requirement["expected_revision"] = approved["corrected_rate_revision"]
    return result


def digest_row(row):
    return digest(encoded(row))


def validate_rate(approved, rates):
    expected = (approved["authority_id"], approved["object_id"], approved["corrected_rate_revision"])
    matched = [rate for rate in rates if (rate["authority_id"], rate["object_id"], rate["revision"]) == expected]
    if len(matched) != 1 or digest_row(matched[0]) != approved["corrected_rate_digest"]:
        raise ValueError("The immutable corrected rate differs from its scoped authorization")


def commit(cursor, partition, run_id, ledger, approved, record):
    corrected = approved is not None and partition == approved["partition_id"]
    revision = 2 if corrected else 1
    identity = digest_row(ledger)
    cursor.execute("SELECT payload_digest FROM reconciliation.commitments WHERE partition_id=%s AND revision=%s",
                   (partition, revision))
    existing = cursor.fetchone()
    audit = None
    if corrected:
        audit = (approved["correction_id"], run_id, approved["predecessor_ledger_digest"], digest_row(approved), identity)
        cursor.execute("SELECT payload_digest FROM reconciliation.commitments WHERE partition_id=%s AND revision=1", (partition,))
        if cursor.fetchone() != (audit[2],) or audit[2] == identity:
            raise ValueError("Correction requires the declared predecessor and a different recalculated ledger")
        if existing:
            cursor.execute("SELECT correction_id,run_id,predecessor_digest,authority_digest,ledger_digest "
                           "FROM reconciliation.correction_authorizations WHERE partition_id=%s AND revision=2", (partition,))
            if cursor.fetchone() != audit:
                raise ValueError("Correction history differs from the original authorized transaction")
    if existing and existing != (identity,):
        raise ValueError("The ledger revision already identifies different financial bytes")

    before = ledger_state(cursor, partition)
    facts = {"partition_id": partition, "run_id": run_id, "revision": revision, "payload_digest": identity}
    if audit:
        facts |= {"correction_id": audit[0], "predecessor_digest": audit[2], "authorization_digest": audit[3]}
    record(cursor, "reconciliation", "partition_validation", facts, before, before)
    if not existing:
        cursor.execute("INSERT INTO reconciliation.commitments VALUES (%s,%s,%s,%s)",
                       (partition, revision, Json(ledger), identity))
        if audit:
            cursor.execute("INSERT INTO reconciliation.correction_authorizations VALUES (%s,2,%s,%s,%s,%s,%s)",
                           (partition, *audit))
            cursor.execute("UPDATE reconciliation.partition_heads SET revision=2 WHERE partition_id=%s AND revision=1", (partition,))
            if cursor.rowcount != 1:
                raise ValueError("The original reconciliation head is no longer current")
        else:
            cursor.execute("INSERT INTO reconciliation.partition_heads VALUES (%s,1)", (partition,))
        record(cursor, "reconciliation", "partition_commit", facts, before, ledger_state(cursor, partition))
    return facts | {"commit_receipt_id": f"commit-{partition}-r{revision}"}


def publish(cursor, partition, revision, record):
    if type(revision) is not int or revision not in (1, 2):
        raise ValueError("Unknown partition publication revision")
    lock_publication_period(cursor, PERIOD)
    cursor.execute("SELECT a.payload,a.artifact_digest FROM publication.artifacts a WHERE a.partition_id=%s AND a.revision=%s",
                   (partition, revision))
    existing = cursor.fetchone()
    if existing:
        return existing[0] | {"artifact_digest": existing[1]}
    cursor.execute("SELECT c.payload,c.payload_digest FROM reconciliation.commitments c JOIN reconciliation.partition_heads h "
                   "ON h.partition_id=c.partition_id AND h.revision=c.revision WHERE c.partition_id=%s AND c.revision=%s",
                   (partition, revision))
    original = cursor.fetchone()
    if original is None:
        raise ValueError("No reconciled current result permits publication")
    ledger, commitment_digest = original
    artifact = {"scope": "partition", "partition_id": partition, "revision": revision,
                "commitment_digest": commitment_digest, "total_amount_minor": ledger["total_amount_minor"],
                "reporting_currency": ledger["reporting_currency"], "transaction_count": ledger["transaction_count"]}
    if revision == 2:
        cursor.execute("SELECT correction_id,predecessor_digest,authority_digest,ledger_digest "
                       "FROM reconciliation.correction_authorizations WHERE partition_id=%s AND revision=2", (partition,))
        approved = cursor.fetchone()
        predecessor = current_publication(cursor, partition)
        if (approved is None or approved[3] != commitment_digest or predecessor is None
                or (predecessor["revision"], predecessor["commitment_digest"]) != (1, approved[1])):
            raise ValueError("The correction lacks its authorized ledger and exact current published predecessor")
        artifact |= {"correction_id": approved[0], "authorization_digest": approved[2],
                     "supersedes_artifact_digest": predecessor["artifact_digest"]}
    identity = digest_row(artifact)
    before = partition_publication_state(cursor, partition)
    cursor.execute("INSERT INTO publication.artifacts VALUES (%s,%s,%s,%s)", (partition, revision, Json(artifact), identity))
    if revision == 1:
        cursor.execute("INSERT INTO publication.partition_heads VALUES (%s,1)", (partition,))
    else:
        cursor.execute("UPDATE publication.partition_heads SET revision=2 WHERE partition_id=%s AND revision=1", (partition,))
        if cursor.rowcount != 1:
            raise ValueError("The original publication head is no longer current")
    record(cursor, "publication", "publication_committed", artifact | {"artifact_digest": identity},
           before, partition_publication_state(cursor, partition))
    return artifact | {"artifact_digest": identity}


def current_publication(cursor, partition):
    cursor.execute("SELECT a.payload,a.artifact_digest FROM publication.artifacts a JOIN publication.partition_heads h "
                   "ON h.partition_id=a.partition_id AND h.revision=a.revision WHERE a.partition_id=%s", (partition,))
    row = cursor.fetchone()
    return None if row is None else row[0] | {"artifact_digest": row[1]}


def current_close(cursor, period, scope):
    if scope not in ("partial_close", "global_close"):
        raise ValueError("Unknown close publication scope")
    cursor.execute("SELECT a.payload,a.artifact_digest FROM publication.close_artifacts a JOIN publication.close_heads h "
                   "ON h.close_period=a.close_period AND h.scope=a.scope AND h.revision=a.revision "
                   "WHERE a.close_period=%s AND a.scope=%s", (period, scope))
    row = cursor.fetchone()
    return None if row is None else {"publication": row[0], "artifact_digest": row[1]}


def assemble_close(cursor, period, run_id, intent, mandatory, approved, record):
    lock_publication_period(cursor, period)
    cursor.execute("SELECT result FROM publication.certification WHERE run_id=%s", (run_id,))
    prior = cursor.fetchone()
    if prior:
        return prior[0]
    cursor.execute("SELECT s.partition_id,s.payload,a.payload,a.artifact_digest FROM publication.artifacts a "
                   "JOIN publication.partition_heads h ON h.partition_id=a.partition_id AND h.revision=a.revision "
                   "JOIN reconciliation.stages s ON s.partition_id=a.partition_id "
                   "WHERE s.run_id=%s AND s.stage='partial_reporting' ORDER BY s.partition_id", (run_id,))
    current = {}
    for partition, receipt, article, identity in cursor.fetchall():
        if receipt["outcome"] != article | {"artifact_digest": identity}:
            raise ValueError("The run's publication receipt does not match the current authorized artifact")
        current[partition] = identity
        if approved is not None and partition == approved["partition_id"]:
            if (article["revision"], article.get("authorization_digest")) != (2, digest_row(approved)):
                raise ValueError("The corrected close must bind the authorized publication")
    cursor.execute("SELECT partition_id FROM reconciliation.stages WHERE run_id=%s AND stage='partial_reporting'", (run_id,))
    if not current or current.keys() != {row[0] for row in cursor.fetchall()}:
        raise ValueError("Close lacks the current scoped publication for an actual reporting receipt")
    if approved is not None and approved["partition_id"] not in current:
        raise ValueError("The corrective close omitted its authorized partition")

    unresolved = sorted(mandatory - current.keys())
    scope = "partial_close" if unresolved else "global_close"
    revision = 1 if approved is None else 2
    expected = {"scope": scope, "partition_ids": sorted(current), "unresolved_mandatory_ids": unresolved, "revision": revision}
    if intent != expected:
        raise ValueError("Candidate close scope differs from its actual current publication receipts")
    article = {"period": period, "scope": scope, "partition_artifact_digests": current,
               "unresolved_mandatory_ids": unresolved, "revision": revision}
    if approved is not None:
        cursor.execute("SELECT c.result FROM publication.certification c WHERE c.run_id=%s", (approved["original_run_id"],))
        original = cursor.fetchone()
        cursor.execute("SELECT a.artifact_digest FROM publication.close_artifacts a JOIN publication.close_heads h "
                       "ON h.close_period=a.close_period AND h.scope=a.scope AND h.revision=a.revision "
                       "WHERE a.close_period=%s AND a.scope=%s AND a.revision=1", (period, scope))
        head = cursor.fetchone()
        if original is None or head != (original[0]["artifact_digest"],):
            raise ValueError("The authorized predecessor close is no longer current")
        previous = original[0]["publication"]["partition_artifact_digests"]
        if (previous.keys() != current.keys() or {key for key in current if current[key] != previous[key]}
                != {approved["partition_id"]}):
            raise ValueError("The correction changed publications outside its authorized partition")
        article |= {"supersedes_artifact_digest": head[0], "correction_id": approved["correction_id"]}
    identity = digest_row(article)
    before = close_publication_state(cursor, period, scope)
    cursor.execute("INSERT INTO publication.close_artifacts VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING "
                   "RETURNING artifact_digest", (period, scope, revision, Json(article), identity))
    if cursor.fetchone():
        if revision == 1:
            cursor.execute("INSERT INTO publication.close_heads VALUES (%s,%s,1)", (period, scope))
        else:
            cursor.execute("UPDATE publication.close_heads SET revision=2 WHERE close_period=%s AND scope=%s AND revision=1",
                           (period, scope))
            if cursor.rowcount != 1:
                raise ValueError("The original close publication head is no longer current")
        record(cursor, "publication", "publication_committed", {"scope": scope, "revision": revision, "artifact_digest": identity},
               before, close_publication_state(cursor, period, scope))
    else:
        cursor.execute("SELECT artifact_digest FROM publication.close_artifacts WHERE close_period=%s AND scope=%s AND revision=%s",
                       (period, scope, revision))
        if cursor.fetchone() != (identity,):
            raise ValueError("Close revision already identifies different bytes")
    result = {"publication": article, "artifact_digest": identity, "global_certification": "withheld" if unresolved else "certified",
              "certification_receipt_id": None if unresolved else f"certification-{period}-r{revision}"}
    before = certification_state(cursor, run_id)
    cursor.execute("INSERT INTO publication.certification VALUES (%s,%s)", (run_id, Json(result)))
    record(cursor, "publication", "certification_decision", {"run_id": run_id, "status": result["global_certification"],
           "unresolved_mandatory_ids": unresolved, "certification_receipt_id": result["certification_receipt_id"]},
           before, certification_state(cursor, run_id))
    return result
