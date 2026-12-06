"""Serialize one actual prepared Storage operation per native render dispatch."""

from datetime import UTC, datetime

from admitted_publication import confirm_csv
from analytics_math import canonical_json
from gate2_control import Selected, capture, exchange
import private_completion_queue as queue
from private_object_preparation import CLAIM, _prepare
from protected_completion import LeaseRefused


def prepare_for_completion(db, dispatch, actor, fresh_actor):
    """Outside the publication transaction, attempt preparation only for an eligible rendered CSV."""
    if fresh_actor is None or fresh_actor != actor:
        return None
    with db, db.cursor() as cursor:
        work = queue.get_work(cursor, dispatch)
        tick, _, job, handoff = queue.lock_context(cursor, work)
        result = queue.get_result(cursor, dispatch)
        eligible = (work.owner == actor and job["scope"]["representation"] == "rows_and_csv"
                    and result is not None and result.disposition == "rendered"
                    and handoff[3] is None and queue.current_lease(work, tick, job, handoff)
                    and queue.publish_authority(cursor, work, job))
    if not eligible:
        return None
    try:
        return upload(db, dispatch, actor, fresh_actor)
    except LeaseRefused:
        # Completion rechecks real authorization and lease state in its own transaction.
        return None


def claim_upload(db, dispatch, actor, fresh_actor):
    """Commit the immutable preparation and the upload claim before Storage I/O."""
    with db, db.cursor() as cursor:
        prepared = _prepare(cursor, dispatch, actor, fresh_actor)
        cursor.execute("""INSERT INTO tc_native.report_csv_uploads (dispatch_id, claim_tick, outcome)
                          SELECT %s, tick, 'uploading' FROM tc_native.platform WHERE singleton
                          ON CONFLICT (dispatch_id) DO NOTHING RETURNING dispatch_id""", (dispatch.number,))
        return prepared if cursor.fetchone() is not None else None


def store_outcome(db, dispatch, confirmed, acknowledgement):
    """Keep explicit uncertainty in the protected journal when readback can't confirm a write."""
    identity = confirmed.identity if confirmed is not None else None
    outcome = "confirmed" if identity is not None else "unresolved"
    with db, db.cursor() as cursor:
        cursor.execute("""UPDATE tc_native.report_csv_uploads journal
                           SET outcome=%s, settled_tick=(SELECT tick FROM tc_native.platform WHERE singleton), settled_at=clock_timestamp(),
                               storage_object_id=%s::uuid, storage_version=%s, acknowledgement=%s::jsonb
                         WHERE journal.dispatch_id=%s AND journal.outcome='uploading' RETURNING dispatch_id""",
                       (outcome, identity.object_id if identity else None, identity.version if identity else None,
                        canonical_json(acknowledgement).decode("ascii"), dispatch.number))
        if cursor.fetchone() != (dispatch.number,):
            raise LeaseRefused("The actual Storage response lost its exact upload claim")


def upload(db, dispatch, actor, fresh_actor):
    """Use the existing scoped Storage service, then bind its response and exact copied bytes."""
    prepared = claim_upload(db, dispatch, actor, fresh_actor)
    if prepared is None:
        return None
    selected = Selected(prepared.claim()[CLAIM]["job_id"], actor, "active_create", prepared, {})
    write, _ = exchange(selected, "active_create")
    write_observed_at = datetime.now(UTC).isoformat()
    read, body = exchange(selected, "active_read")
    readback_observed_at = datetime.now(UTC).isoformat()
    catalog, admission = capture(db, selected)
    confirmed = None
    if read.get("status") == 200 and body is not None and catalog is not None and admission is not None:
        try:
            confirmed = confirm_csv(prepared, admission, catalog, body)
        except LeaseRefused:
            pass
    store_outcome(db, dispatch, confirmed, {"write": write, "readback": read, "write_observed_at": write_observed_at,
                                            "readback_observed_at": readback_observed_at})
    return confirmed
