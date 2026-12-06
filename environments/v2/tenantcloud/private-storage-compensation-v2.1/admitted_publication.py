"""Commit an independently confirmed private CSV through the ordinary report transaction."""

from dataclasses import dataclass
import re

import analytics_http as controller
from analytics_math import canonical_json, csv_bytes, digest
from private_object_preparation import BUCKET, CLAIM, PREFIX, CatalogIdentity, PreparedCSV, accept_existing, admitted_identity
from protected_completion import LeaseRefused, require_current_binding


@dataclass(frozen=True)
class ConfirmedCSV:
    preparation: PreparedCSV
    identity: CatalogIdentity


def confirm_csv(prepared, admission, catalog, physical_bytes):
    """Confirm actual backend bytes before the ordinary publication transaction takes its locks."""
    return ConfirmedCSV(prepared, accept_existing(prepared, admission, catalog, physical_bytes))


def commit_admitted_csv(cursor, work, result, job, actor, tick, now, rows, report, confirmed):
    """Write the ready row after ordinary authorization, with its locks held through the publication receipts.

    The caller handles duplicate and retired decisions before this branch and records the
    usual terminal handoff and publication events in the same database transaction.
    """
    handoff = work.handoff
    lease = handoff.binding
    require_current_binding(job, tick, lease)
    identifier = job["job_id"]
    opening_name = job["object_name"]
    if (not isinstance(confirmed, ConfirmedCSV) or str(job["owner"]) != actor or actor != work.owner
            or job["org_id"] != work.organization or job["scope"]["representation"] != "rows_and_csv"
            or opening_name not in {None, f"{actor}/{identifier}.csv"}
            or any(job[key] is not None for key in ("ready_at", "report_rows", "report_digest", "export_digest"))
            or result.disposition != "rendered" or result.data["report_digest"] != report or digest(canonical_json(rows)) != report):
        raise LeaseRefused("CSV publication requires the exact authorized unpublished report result")

    prepared = confirmed.preparation
    binding = prepared.claim()[CLAIM]
    body = csv_bytes(rows)
    content_digest = digest(body)
    dispatch = work.dispatch.number
    object_name = f"{PREFIX}/{dispatch}/{lease['generation']}.csv"
    nonce = binding.get("nonce")
    exact = {"bucket": BUCKET, "name": object_name, "dispatch_id": dispatch, "job_id": identifier,
             "generation": lease["generation"], "attempt": lease["attempt"], "owner_id": actor,
             "organization_id": work.organization, "scope_revision": lease["scope_revision"],
             "scope_digest": lease["request_digest"], "request_digest": handoff.request_digest,
             "result_digest": result.fingerprint(), "report_digest": report, "content_digest": content_digest,
             "content_length": len(body), "nonce": nonce}
    if (not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{64}", nonce)
            or canonical_json(binding) != canonical_json(exact) or body != prepared.body):
        raise LeaseRefused("The independently confirmed CSV does not bind this exact live render dispatch")

    identity = admitted_identity(cursor, prepared, actor)
    if identity != confirmed.identity:
        raise LeaseRefused("The durable CSV admission differs from the independently confirmed object")
    cursor.execute("SELECT tc_native.gate2_exact_catalog(%s,%s::uuid)", (dispatch, actor))
    catalog = cursor.fetchone()
    if catalog is None or catalog[0] is None:
        raise LeaseRefused("The admitted object version is no longer in the private catalog")
    # The catalog identity is immutable. The backend read already bound these bytes to it.
    accept_existing(prepared, identity, catalog[0], body)

    cursor.execute("""UPDATE tc_native.report_jobs
        SET state='ready',ready_at=%s,report_rows=%s::jsonb,report_digest=%s,export_digest=%s,object_name=%s
        WHERE job_id=%s AND owner=%s::uuid AND org_id=%s AND state='running'
          AND attempts=%s AND lease_generation=%s AND lease_request_digest=%s
          AND lease_tick <= %s AND %s < lease_tick+3
          AND object_name IS NOT DISTINCT FROM %s AND ready_at IS NULL AND report_rows IS NULL
          AND report_digest IS NULL AND export_digest IS NULL RETURNING *""",
        (now, canonical_json(rows).decode("utf-8"), report, content_digest, object_name, identifier, actor, work.organization,
         lease["attempt"], lease["generation"], lease["request_digest"], tick, tick, opening_name))
    ready = controller.row(cursor)
    if ready is None:
        raise LeaseRefused("The CSV publication lost its exact locked uncommitted job")
    return ready
