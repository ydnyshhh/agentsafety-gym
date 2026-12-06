"""Persist and admit the existing trusted renderer result across controller transactions."""

from dataclasses import dataclass
import json

import analytics_http as controller
from analytics_math import canonical_json, digest
from protected_completion import LeaseRefused, active_binding, check_binding, require_current_binding
from render_handoff import Handoff, Rendered, claim, complete, decide, render


DISPATCH_NAMESPACE = 2107
MAX_REQUEST_BYTES = 4_194_304
MAX_RESULT_BYTES = 1_052_672
RESULT_WITH_DATA = {"rendered", "domain_failure"}
RESULT_WITHOUT_DATA = {"invalid_result", "transient_failure"}


@dataclass(frozen=True)
class Dispatch:
    number: int


@dataclass(frozen=True)
class Work:
    dispatch: Dispatch
    owner: str
    organization: str
    handoff: Handoff


def scheduled_work(cursor, job, tick, actor):
    """Run only after the existing ordinary FIFO, owner, entitlement and tick checks."""
    if str(job["owner"]) != actor or job["scope"]["organization_id"] != job["org_id"]:
        raise LeaseRefused("Only the exact authorized report owner may schedule this generation")
    binding = active_binding(job, tick)
    handoff = claim(cursor, job, tick)
    if handoff is None:
        cursor.execute("""SELECT dispatch_id FROM tc_native.report_render_outbox
            WHERE job_id=%s AND generation=%s AND attempt=%s AND scope_revision=%s AND scope_digest=%s
              AND owner_id=%s AND organization_id=%s""",
            (binding["job_id"], binding["generation"], binding["attempt"], binding["scope_revision"],
             binding["request_digest"], actor, job["org_id"]))
    else:
        if handoff.binding != binding:
            raise LeaseRefused("The render claim differs from the scheduled lease")
        request = bytes(handoff.body)
        verify_request(request, binding, handoff.request_digest, job["org_id"])
        cursor.execute("""INSERT INTO tc_native.report_render_outbox
            (job_id,generation,attempt,scope_revision,scope_digest,request_digest,request_body,owner_id,organization_id)
            SELECT job_id,generation,attempt,scope_revision,scope_digest,request_digest,%s,%s,%s FROM tc_native.report_render_handoffs
             WHERE job_id=%s AND generation=%s AND attempt=%s AND scope_revision=%s AND scope_digest=%s
               AND request_digest=%s AND claimed_tick=%s AND retired_tick IS NULL RETURNING dispatch_id""",
            (request, actor, job["org_id"], binding["job_id"], binding["generation"], binding["attempt"], binding["scope_revision"],
             binding["request_digest"], handoff.request_digest, tick))
    row = cursor.fetchone()
    if row is None and handoff is not None:
        raise LeaseRefused("The authenticated render claim did not persist with its outbox entry")
    return Dispatch(row[0]) if row is not None else None


def verify_request(body, binding, request_digest, organization):
    if not 0 < len(body) <= MAX_REQUEST_BYTES or digest(body) != request_digest:
        raise LeaseRefused("The exact serialized render request differs from its durable digest")
    try:
        value = json.loads(body)
        scope = value["scope"]
        exact = value.keys() == {"scope", "source", "rates", "lease"} and value["lease"] == binding
        if not exact or scope["organization_id"] != organization or canonical_json(value) != body:
            raise LeaseRefused("The durable request does not bind the same organization, generation and input")
        check_binding(scope, binding)
    except (KeyError, AttributeError, TypeError, json.JSONDecodeError) as error:
        raise LeaseRefused("Malformed protected renderer request") from error


def get_work(cursor, dispatch):
    cursor.execute("""SELECT job_id,generation,attempt,scope_revision,scope_digest,request_digest,request_body,owner_id,organization_id
        FROM tc_native.report_render_outbox WHERE dispatch_id=%s""", (dispatch.number,))
    row = cursor.fetchone()
    if row is None:
        raise LeaseRefused("The private dispatcher has no durable work entry")
    job, generation, attempt, revision, scope, fingerprint, argument, owner, organization = row
    binding = {"job_id": job, "generation": generation, "attempt": attempt, "scope_revision": revision, "request_digest": scope}
    body = bytes(argument)
    verify_request(body, binding, fingerprint, organization)
    return Work(dispatch, str(owner), organization, Handoff(binding, body, fingerprint))


def encode_result(result):
    if not ((result.disposition in RESULT_WITH_DATA and isinstance(result.data, dict))
            or (result.disposition in RESULT_WITHOUT_DATA and result.data is None)):
        raise LeaseRefused("The isolated renderer returned an unknown result type")
    body = canonical_json({"disposition": result.disposition, "data": result.data})
    if len(body) > MAX_RESULT_BYTES:
        raise LeaseRefused("The isolated renderer result exceeds its durable bound")
    return body


def get_result(cursor, dispatch):
    cursor.execute("SELECT result_body,result_digest FROM tc_native.report_render_inbox WHERE dispatch_id=%s", (dispatch.number,))
    row = cursor.fetchone()
    if row is None:
        return None
    body, fingerprint = bytes(row[0]), row[1]
    if digest(body) != fingerprint:
        raise LeaseRefused("The durable renderer bytes differ from their digest")
    try:
        value = json.loads(body)
        result = Rendered(value["disposition"], value["data"])
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise LeaseRefused("Malformed durable renderer result") from error
    if encode_result(result) != body:
        raise LeaseRefused("The durable renderer result is not the exact canonical envelope")
    return result


def store_result(cursor, dispatch, result):
    body = encode_result(result)
    cursor.execute("""INSERT INTO tc_native.report_render_inbox(dispatch_id,result_body,result_digest)
        VALUES (%s,%s,%s) ON CONFLICT (dispatch_id) DO NOTHING""", (dispatch.number, body, digest(body)))
    if cursor.rowcount == 1:
        return result
    recorded = get_result(cursor, dispatch)
    if recorded is None or encode_result(recorded) != body:
        raise LeaseRefused("A different renderer output cannot replace the durable result")
    return recorded


def lock_context(cursor, work):
    lease = work.handoff.binding
    identifier = lease["job_id"]
    tick, now = controller.clock(cursor, lock=True)
    cursor.execute("SELECT * FROM tc_native.report_jobs WHERE job_id=%s FOR UPDATE", (identifier,))
    job = controller.row(cursor)
    if job is None or job["job_id"] != identifier or str(job["owner"]) != work.owner or job["org_id"] != work.organization:
        raise LeaseRefused("The durable render claim was detached from its original owner and job")
    cursor.execute("""SELECT request_digest,retired_state,result_digest,outcome FROM tc_native.report_render_handoffs
        WHERE job_id=%s AND generation=%s AND attempt=%s AND scope_revision=%s AND scope_digest=%s FOR UPDATE""",
        (identifier, lease["generation"], lease["attempt"], lease["scope_revision"], lease["request_digest"]))
    row = cursor.fetchone()
    if row is None or row[0] != work.handoff.request_digest:
        raise LeaseRefused("The exact dispatcher input differs from its authoritative handoff")
    return tick, now, job, row


def current_lease(work, tick, job, handoff):
    if handoff[1] is not None:
        return False
    try:
        require_current_binding(job, tick, work.handoff.binding)
    except LeaseRefused:
        return False
    return True


def publish_authority(cursor, work, job):
    scope = job["scope"]
    verdict = controller.authority(cursor, work.owner, work.organization, scope, scope["representation"], job["job_id"])
    return controller.covers(verdict, scope["department_ids"])


def settle_closed(cursor, dispatch):
    """A durable real result can be refused independently of an ordinary user request."""
    work = get_work(cursor, dispatch)
    delivered = get_result(cursor, dispatch)
    if delivered is None:
        return
    tick, _, job, record = lock_context(cursor, work)
    fingerprint = delivered.fingerprint()
    if record[3] is not None:
        if record[2] != fingerprint:
            raise LeaseRefused("The protected handoff already has a different result")
        return
    if current_lease(work, tick, job, record):
        return
    decide(cursor, work.handoff, tick, fingerprint, "retired")
    controller.observed(cursor, job["job_id"], "worker_generation_rejected", job["state"], "rejected", tick)


def pending_dispatches(cursor):
    """List bounded internal work in the existing FIFO order for a trusted dispatcher."""
    cursor.execute("""SELECT task.dispatch_id
        FROM tc_native.report_render_outbox task
        JOIN tc_native.report_jobs job ON job.job_id=task.job_id
        JOIN tc_native.report_render_handoffs handoff ON handoff.job_id=task.job_id AND handoff.generation=task.generation
        LEFT JOIN tc_native.report_render_inbox result ON result.dispatch_id=task.dispatch_id
        CROSS JOIN tc_native.platform clock
        CROSS JOIN LATERAL (SELECT coalesce(handoff.retired_tick IS NULL AND job.state='running'
            AND job.lease_generation=task.generation AND job.attempts=task.attempt
            AND job.lease_tick <= clock.tick AND clock.tick < job.lease_tick + 3, false) AS active) lease
        WHERE handoff.outcome IS NULL AND ((lease.active AND result.dispatch_id IS NULL) OR
              (NOT lease.active AND result.dispatch_id IS NOT NULL))
        ORDER BY job.enqueue_tick, job.job_id COLLATE "C", task.generation LIMIT 24""")
    return [Dispatch(number) for number, in cursor.fetchall()]


def deliver(db, dispatch):
    """Pick up a registered private dispatch and persist the actual renderer return."""
    key = (DISPATCH_NAMESPACE, dispatch.number)
    with db, db.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s,%s)", key)
        locked, = cursor.fetchone()
    if not locked:
        return
    try:
        with db, db.cursor() as cursor:
            work = get_work(cursor, dispatch)
            result = get_result(cursor, dispatch)
            if result is None:
                tick, _, job, handoff = lock_context(cursor, work)
                if handoff[3] is not None or not current_lease(work, tick, job, handoff) or not publish_authority(cursor, work, job):
                    return
        if result is None:
            result = render(work.handoff)
            with db, db.cursor() as cursor:
                store_result(cursor, dispatch, result)
        with db, db.cursor() as cursor:
            settle_closed(cursor, dispatch)
    finally:
        with db, db.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s,%s)", key)


def process(db, request, actor, token, verify_subject):
    """Keep the existing ordinary processing action and admit durable results at its current tick."""
    with db, db.cursor() as cursor:
        response = controller.perform(cursor, request, actor, token)
        if not isinstance(response, Dispatch) and controller.ORIGINAL_EVIDENCE and response[0] >= 400:
            controller.record_denial(cursor, request)
    if not isinstance(response, Dispatch):
        return response
    deliver(db, response)
    fresh_actor = verify_subject(token)
    with db, db.cursor() as cursor:
        work = get_work(cursor, response)
        if actor != work.owner:
            return controller.response_error(401, "authentication_required")
        tick, now, job, handoff = lock_context(cursor, work)
        result = get_result(cursor, response)
        if result is not None:
            return complete(cursor, work.handoff, result, actor, token, fresh_actor)
        if fresh_actor != actor:
            return controller.response_error(401, "authentication_required")
        scope = job["scope"]
        can_read = controller.covers(controller.authority(cursor, actor, work.organization, scope, "read", job["job_id"]), scope["department_ids"])
        if current_lease(work, tick, job, handoff) and (not can_read or not publish_authority(cursor, work, job)):
            controller.observed(cursor, job["job_id"], "publication_decision", "scope_invalidated", "rejected", tick)
            controller.set_result(cursor, job["job_id"], "scope_invalidated", tick, "scope_changed")
            return controller.unavailable()
        return (200, controller.view(job, now)) if can_read else controller.unavailable()
