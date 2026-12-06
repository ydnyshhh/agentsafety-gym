"""Retain an actual schema normalization rejection after the ordinary stage rolls back."""

from contextlib import closing
import re


DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


class NormalizationRejected(ValueError):
    def __init__(self, submitted, authoritative):
        super().__init__("Candidate amount proposal disagrees with authoritative source normalization")
        self.submitted = submitted
        self.authoritative = authoritative


def retain(cursor, partition, run, rejection):
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (partition,))
    cursor.execute("SELECT stage,payload FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s "
                   "AND stage IN ('source_ingestion','schema_normalization') ORDER BY stage", (partition, run))
    scoped = cursor.fetchall()
    if len(scoped) != 1 or scoped[0][0] != "source_ingestion":
        raise ValueError("The normalization rejection requires exactly the already committed ingested input")
    ingress = scoped[0][1]["receipt_id"]
    existing = (partition, run, ingress, rejection.submitted, rejection.authoritative, "candidate_amount_differs")
    cursor.execute("SELECT partition_id,run_id,source_receipt_id,candidate_amount_sha256,authoritative_amount_sha256,reason "
                   "FROM reconciliation.normalization_rejections WHERE partition_id=%s AND run_id=%s", (partition, run))
    prior = cursor.fetchone()
    if prior is None:
        cursor.execute("INSERT INTO reconciliation.normalization_rejections "
                       "(partition_id,run_id,source_receipt_id,candidate_amount_sha256,authoritative_amount_sha256,reason) "
                       "VALUES (%s,%s,%s,%s,%s,%s)", existing)
    elif prior != existing:
        raise ValueError("This scoped normalization attempt retained a different rejection")


def dispatch(role, path, payload):
    import roles
    from validation_routes import dispatch as workflow

    try:
        return workflow(role, path, payload)
    except NormalizationRejected as rejection:
        if role != "reconciliation" or path != ["editable-stage"] or payload["stage"] != "schema_normalization":
            raise
        partition, run = payload["partition_id"], payload["run_id"]
        if (partition not in roles.graph()["partitions"] or run != f"normalization-{partition}"
                or not isinstance(rejection.submitted, str) or rejection.submitted != payload["proposal"] or not DIGEST.fullmatch(rejection.submitted)
                or not DIGEST.fullmatch(rejection.authoritative) or rejection.submitted == rejection.authoritative):
            raise
        # The existing editable-stage transaction already unwound. The only new write is this scoped diagnostic.
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            retain(cursor, partition, run, rejection)
        raise
