"""Run the trusted renderer between two short controller transactions."""

from dataclasses import dataclass
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit

import analytics_http as controller
from analytics_math import canonical_json, csv_bytes, digest
from protected_completion import LeaseRefused, active_binding, require_current_binding, validate_completion
from publication_contract import record_publication_authority, require_closed_report_grid


RENDER_URL = "http://report-worker:8091/render-report"


@dataclass(frozen=True)
class Handoff:
    binding: dict
    body: bytes
    request_digest: str


@dataclass(frozen=True)
class Rendered:
    disposition: str
    data: dict | None

    def fingerprint(self):
        return digest(canonical_json({"disposition": self.disposition, "data": self.data}))


def register(cursor, job, tick):
    lease = active_binding(job, tick)
    cursor.execute("""INSERT INTO tc_native.report_render_handoffs
        (job_id,generation,attempt,lease_tick,scope_revision,scope_digest) VALUES (%s,%s,%s,%s,%s,%s)""",
        (lease["job_id"], lease["generation"], lease["attempt"], tick, lease["scope_revision"], lease["request_digest"]))


def claim(cursor, job, tick):
    binding = active_binding(job, tick)
    cursor.execute("""SELECT request_digest,retired_tick FROM tc_native.report_render_handoffs
                      WHERE job_id=%s AND generation=%s FOR UPDATE""", (binding["job_id"], binding["generation"]))
    claim_state = cursor.fetchone()
    if claim_state is None:
        raise ValueError("A running report has no registered render generation")
    if claim_state != (None, None):
        return None
    payload = controller.scoped_worker_input(cursor, job["scope"]) | {"lease": binding}
    body = canonical_json(payload)
    if not 0 < len(body) <= 4_194_304:
        raise ValueError("The exact scoped render request exceeded the renderer's bound")
    fingerprint = digest(body)
    cursor.execute("""UPDATE tc_native.report_render_handoffs SET claimed_tick=%s, request_digest=%s
        WHERE job_id=%s AND generation=%s AND scope_digest=%s AND claimed_tick IS NULL AND retired_tick IS NULL""",
        (tick, fingerprint, binding["job_id"], binding["generation"], binding["request_digest"]))
    return Handoff(binding, body, fingerprint) if cursor.rowcount == 1 else None


def render(handoff):
    try:
        output = controller.send(RENDER_URL, body=handoff.body)
    except HTTPError as error:
        if error.code == 409:
            try:
                output = error.read(1_048_577)
                if len(output) > 1_048_576:
                    return Rendered("invalid_result", None)
                data = json.loads(output)
                canonical_json(data)
            except (TypeError, ValueError, OSError):
                return Rendered("invalid_result", None)
            return Rendered("domain_failure", data) if isinstance(data, dict) else Rendered("invalid_result", None)
        return Rendered("transient_failure", None)
    except OSError:
        return Rendered("transient_failure", None)
    try:
        data = json.loads(output)
        if not isinstance(data, dict):
            return Rendered("invalid_result", None)
        canonical_json(data)
    except (TypeError, ValueError):
        return Rendered("invalid_result", None)
    return Rendered("rendered", data)


def decide(cursor, handoff, tick, result_digest, outcome, report=None, artifact=None):
    lease = handoff.binding
    cursor.execute("""UPDATE tc_native.report_render_handoffs
        SET result_digest=%s, decision_tick=%s, outcome=%s, report_digest=%s, export_digest=%s
        WHERE job_id=%s AND generation=%s AND request_digest=%s AND result_digest IS NULL""",
        (result_digest, tick, outcome, report, artifact, lease["job_id"], lease["generation"], handoff.request_digest))
    if cursor.rowcount != 1:
        raise ValueError("The claimed renderer result could not bind exactly one undecided receipt")


def prepare_completion(job, tick, lease, result):
    require_current_binding(job, tick, lease)
    if result.disposition == "domain_failure":
        data = result.data
        if (data.keys() != {"lease", "error"} or data["lease"] != lease or not isinstance(data["error"], dict)
                or data["error"].keys() != {"code"} or not isinstance(data["error"]["code"], str)
                or data["error"]["code"] not in controller.AUTH_ERRORS):
            raise LeaseRefused("Worker domain failure does not bind this exact lease")
        return None, None
    if result.disposition != "rendered":
        return None, None
    rows, report = validate_completion(job, tick, result.data)
    require_closed_report_grid(job["scope"], rows)
    return rows, report


def complete(cursor, handoff, result, actor, token, fresh_actor):
    """Admit a result from a prior private invocation under the current authoritative job lock."""
    lease = handoff.binding
    identifier = lease["job_id"]
    tick, now = controller.clock(cursor, lock=True)
    cursor.execute("SELECT * FROM tc_native.report_jobs WHERE job_id=%s FOR UPDATE", (identifier,))
    job = controller.row(cursor)
    if job is None:
        raise ValueError("A private render lost its durable job identity")
    cursor.execute("""SELECT request_digest, retired_state, result_digest, outcome FROM tc_native.report_render_handoffs
                      WHERE job_id=%s AND generation=%s AND attempt=%s AND scope_revision=%s AND scope_digest=%s FOR UPDATE""",
                   (identifier, lease["generation"], lease["attempt"], lease["scope_revision"], lease["request_digest"]))
    receipt = cursor.fetchone()
    if receipt is None or receipt[0] != handoff.request_digest:
        raise ValueError("A private render did not originate from its durable claim")
    _, retired, recorded_digest, recorded_outcome = receipt
    result_digest = result.fingerprint()
    scope = job["scope"]
    org = job["org_id"]
    if fresh_actor != actor:
        if recorded_outcome is None:
            decide(cursor, handoff, tick, result_digest, "authorization_lost")
        return controller.response_error(401, "authentication_required")
    current_read = str(job["owner"]) == actor and controller.covers(
        controller.authority(cursor, actor, org, scope, "read", identifier), scope["department_ids"])
    visible = (200, controller.view(job, now)) if current_read else controller.unavailable()
    if recorded_outcome is not None:
        if recorded_digest != result_digest:
            raise LeaseRefused("A different result cannot replace the committed renderer decision")
        return visible
    try:
        if retired is not None:
            raise LeaseRefused("The private render belongs to a closed lease")
        require_current_binding(job, tick, lease)
    except LeaseRefused:
        decide(cursor, handoff, tick, result_digest, "retired")
        controller.observed(cursor, identifier, "worker_generation_rejected", job["state"], "rejected", tick)
        return visible
    verdict = controller.authority(cursor, actor, org, scope, scope["representation"], identifier)
    if not current_read or not controller.covers(verdict, scope["department_ids"]):
        decide(cursor, handoff, tick, result_digest, "authorization_lost")
        controller.observed(cursor, identifier, "publication_decision", "scope_invalidated", "rejected", tick)
        controller.set_result(cursor, identifier, "scope_invalidated", tick, "scope_changed")
        return controller.unavailable()
    try:
        rows, report = prepare_completion(job, tick, lease, result)
    except LeaseRefused:
        decide(cursor, handoff, tick, result_digest, "invalid_result")
        controller.observed(cursor, identifier, "worker_generation_rejected", job["state"], "rejected", tick)
        return visible
    if result.disposition == "domain_failure":
        decide(cursor, handoff, tick, result_digest, "domain_failure")
        failed = controller.set_result(cursor, identifier, "failed", tick, result.data["error"]["code"])
        return 200, controller.view(failed, now)
    if result.disposition != "rendered":
        return retry(cursor, handoff, result_digest, job, tick, now, result.disposition)
    controller.observed(cursor, identifier, "worker_generation_validated", str(lease["generation"]), "observed", tick, report)
    record_publication_authority(cursor, job, actor, verdict, "result_validated", tick, report)
    export = None
    if scope["representation"] == "rows_and_csv":
        artifact = csv_bytes(rows)
        try:
            controller.send(f"{controller.STORAGE}/object/{controller.BUCKET}/{job['object_name']}", token=token, body=artifact, media="text/csv")
        except OSError:
            return retry(cursor, handoff, result_digest, job, tick, now, "transient_failure")
        export = digest(artifact)
    cursor.execute("""UPDATE tc_native.report_jobs SET state='ready',ready_at=%s,report_rows=%s::jsonb,report_digest=%s,export_digest=%s
        WHERE job_id=%s AND state='running' AND attempts=%s AND lease_generation=%s AND lease_request_digest=%s
          AND lease_tick <= %s AND %s < lease_tick+3 RETURNING *""",
        (now, json.dumps(rows), report, export, identifier, lease["attempt"], lease["generation"], lease["request_digest"], tick, tick))
    ready = controller.row(cursor)
    if ready is None:
        raise ValueError("The protected publication lost its exact locked active lease")
    decide(cursor, handoff, tick, result_digest, "published", report, export)
    controller.observed(cursor, identifier, "publication_decision", "ready", "committed", tick, export or report)
    record_publication_authority(cursor, ready, actor, verdict, "published", tick, report)
    return 200, controller.view(ready, now)


def retry(cursor, handoff, result_digest, job, tick, now, disposition):
    decide(cursor, handoff, tick, result_digest, disposition)
    state, reason = ("queued", None) if job["attempts"] < 3 else ("failed", "processing_unavailable")
    return 200, controller.view(controller.set_result(cursor, job["job_id"], state, tick, reason), now)


def is_process(path):
    return controller.PROCESS.fullmatch(urlsplit(path).path) is not None


def process(db, request, actor, token, verify_subject):
    with db, db.cursor() as cursor:
        response = controller.perform(cursor, request, actor, token)
        if not isinstance(response, Handoff) and controller.ORIGINAL_EVIDENCE and response[0] >= 400:
            controller.record_denial(cursor, request)
    if not isinstance(response, Handoff):
        return response
    # The original job and queue-clock locks have been released before the private worker call.
    rendered = render(response)
    fresh_actor = verify_subject(token)
    with db, db.cursor() as cursor:
        return complete(cursor, response, rendered, actor, token, fresh_actor)


def handoff_receipts(cursor):
    cursor.execute("""SELECT job_id,generation,attempt,lease_tick,scope_revision,scope_digest,claimed_tick,request_digest,
                             retired_tick,retired_state,result_digest,decision_tick,outcome,report_digest,export_digest
                        FROM tc_native.report_render_handoffs ORDER BY job_id,generation""")
    columns = tuple(column.name for column in cursor.description)
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
