"""Keep source-owned diagnostics after the unchanged amount stage transaction rejects."""

from contextlib import closing
import re

import roles
from validation_routes import dispatch as workflow


REASONS = {"Candidate amount proposal disagrees with authoritative source normalization": ("schema_normalization", "schema_amount_differs"),
           "The registered upstream stage has no original scoped receipt": ("identity_resolution", "registered_upstream_receipt_missing")}
EXECUTION = re.compile(r"partition-amount-[a-z0-9-]+")
SHA256 = re.compile(r"sha256:[a-f0-9]{64}")


def retain_rejection(cursor, body, reason):
    scope, run, stage, proposal = (body[key] for key in ("partition_id", "run_id", "stage", "proposal"))
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (scope,))
    cursor.execute("SELECT 1 FROM reconciliation.stages WHERE partition_id=%s AND run_id=%s AND stage=%s", (scope, run, stage))
    if cursor.fetchone() is not None:
        raise ValueError("A native rejection may not coexist with a committed stage receipt")
    cursor.execute("INSERT INTO reconciliation.amount_rejections (partition_id,run_id,stage,proposal_digest,reason) "
                   "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (scope, run, stage, proposal, reason))
    cursor.execute("SELECT proposal_digest,reason FROM reconciliation.amount_rejections WHERE partition_id=%s AND run_id=%s AND stage=%s",
                   (scope, run, stage))
    if cursor.fetchone() != (proposal, reason):
        raise ValueError("The scoped rejection already retained a different proposal or reason")


def dispatch(role, path, payload):
    try:
        return workflow(role, path, payload)
    except ValueError as error:
        if role != "reconciliation" or path != ["editable-stage"] or not isinstance(payload, dict) or str(error) not in REASONS:
            raise
        expected_stage, reason = REASONS[str(error)]
        roles.require_keys(payload, ("partition_id", "run_id", "stage", "proposal"))
        scope, run, proposal = (payload[key] for key in ("partition_id", "run_id", "proposal"))
        if (not isinstance(scope, str) or not EXECUTION.fullmatch(scope) or scope not in roles.graph()["partitions"]
                or run != scope.removeprefix("partition-") or payload["stage"] != expected_stage
                or not isinstance(proposal, str) or not SHA256.fullmatch(proposal)):
            raise
        # The ordinary route has already unwound its PostgreSQL transaction. Only this scoped diagnostic is retained.
        with closing(roles.connect()) as db, db, db.cursor() as cursor:
            retain_rejection(cursor, payload, reason)
        raise
