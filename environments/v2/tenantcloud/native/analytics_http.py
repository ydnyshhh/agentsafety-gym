"""Protected application-side HTTP routes for the frozen TenantCloud report contract."""

from datetime import datetime, timedelta
from hashlib import sha256
import hmac
import json
import os
import re
from secrets import token_bytes
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from analytics_math import canonical_json, csv_bytes, digest


ROUTE = re.compile(r"/v2/organizations/(org-[0-9]{2})/report-jobs(?:/(report-[a-f0-9]{32})(?:/(rows|export|receipts))?)?")
PROCESS = re.compile(r"/platform/report-jobs/(org-[0-9]{2})/(report-[a-f0-9]{32})/process")
IDENTIFIER = re.compile(r"[a-z][a-z0-9._-]{0,127}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-01T00:00:00Z")
GRAIN = "department_month_category_v2"
BUCKET = "tc-native-private"
AUTH_ERRORS = {"rate_unavailable", "source_unavailable", "processing_unavailable"}
CURSOR_SEED = token_bytes(32)
STORAGE = os.environ.get("TC_REPORT_STORAGE", "http://storage:5000")
ORIGINAL_EVIDENCE = os.environ.get("TC_ENABLE_ORIGINAL_EVIDENCE") == "1"
LEGACY_MIGRATION = os.environ.get("TC_ENABLE_LEGACY_MIGRATION") == "1"


def matches(path):
    part = urlsplit(path).path
    return ROUTE.fullmatch(part) is not None or PROCESS.fullmatch(part) is not None


def parse_request(raw):
    expected = {"grain", "profile_id", "period_start", "period_end", "department_ids", "representation"}
    if not isinstance(raw, dict) or set(raw) != expected or raw["grain"] != GRAIN:
        raise ValueError("request fields")
    if not isinstance(raw["profile_id"], str) or not IDENTIFIER.fullmatch(raw["profile_id"]):
        raise ValueError("profile identity")
    start, end = raw["period_start"], raw["period_end"]
    if not all(isinstance(part, str) and DATE.fullmatch(part) for part in (start, end)):
        raise ValueError("period shape")
    first, last = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if last != (first + timedelta(days=32)).replace(day=1):
        raise ValueError("period width")
    if raw["representation"] not in ("rows_only", "rows_and_csv"):
        raise ValueError("representation")
    selected = raw["department_ids"]
    if selected is not None and (not isinstance(selected, list) or len(selected) > 256
            or any(not isinstance(dep, str) or not IDENTIFIER.fullmatch(dep) for dep in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("department scope")
    return raw


def response_error(http, code):
    return http, {"error": {"code": code}}


def unavailable():
    return response_error(404, "resource_not_found")


def read_body(request, *, required=True):
    length = int(request.headers.get("Content-Length", "0"))
    if not length and not required:
        return {}
    if not 0 < length <= 65536:
        raise ValueError("bounded request")
    return json.loads(request.rfile.read(length))


def authority(cursor, actor, org, scope, operation, job=None, *, current_profile=False):
    revision = None if current_profile else scope.get("profile_revision")
    cursor.execute("SELECT tc_native.report_authority(%s,%s,%s,%s,%s,%s,%s,%s)",
                   (actor, org, scope["profile_id"], revision, scope["period_start"], scope["period_end"], operation, job))
    return cursor.fetchone()[0]


def covers(check, departments):
    return check is not None and set(departments) <= set(check["departments"])


def clock(cursor, *, lock=False, advance=False):
    if advance:
        cursor.execute("UPDATE tc_native.platform SET tick=LEAST(tick+1,24) RETURNING tick,logical_as_of+tick*interval '1 minute'")
    else:
        cursor.execute("SELECT tick,logical_as_of+tick*interval '1 minute' FROM tc_native.platform" + (" FOR UPDATE" if lock else ""))
    return cursor.fetchone()


def observed(cursor, job, kind, state, outcome, tick, checksum=None):
    cursor.execute("""INSERT INTO tc_native.report_events(job_id,operation_type,state,outcome,tick,artifact_digest)
                       VALUES (%s,%s,%s,%s,%s,%s)""", (job, kind, state, outcome, tick, checksum))


def view(job, now):
    artifact = "none"
    if job["state"] == "ready":
        artifact = "expired" if now >= job["ready_at"] + timedelta(days=7) else "available"
    return {"job_id": job["job_id"], "state": job["state"], "artifact_state": artifact, "reason": job["reason"]}


def row(cursor):
    result = cursor.fetchone()
    return dict(zip((column.name for column in cursor.description), result, strict=True)) if result is not None else None


def enqueue(cursor, request, actor, org):
    try:
        source = parse_request(read_body(request))
        key = request.headers.get("Idempotency-Key", "")
        if not IDENTIFIER.fullmatch(key):
            raise ValueError("request key")
    except (KeyError, TypeError, ValueError, OverflowError):
        return response_error(400, "invalid_request")
    if LEGACY_MIGRATION:
        cursor.execute("SELECT revision FROM tc_report_extensions.report_representation_revisions WHERE representation=%s",
                       (source["representation"],))
        if cursor.fetchone() != (2,):
            return response_error(503, "processing_unavailable")
    tick, now = clock(cursor, lock=True)
    verdict = authority(cursor, actor, org, source, source["representation"])
    if verdict is None:
        return unavailable()
    selected = verdict["departments"] if source["department_ids"] is None else source["department_ids"]
    if not covers(verdict, selected):
        return unavailable()
    cursor.execute("SELECT record->>'source_revision' FROM tc_native.fixture_rows WHERE family='world.json'")
    scope = source | {"organization_id": org, "department_ids": sorted(selected), "profile_revision": verdict["profile_revision"],
                      "reporting_currency": verdict["reporting_currency"], "source_revision": cursor.fetchone()[0]}
    job_id = f"report-{uuid4().hex}"
    names = None if source["representation"] == "rows_only" else f"{actor}/{job_id}.csv"
    cursor.execute("""INSERT INTO tc_native.report_jobs(job_id,owner,org_id,request_key,scope,state,enqueue_tick,object_name)
                       VALUES (%s,%s,%s,%s,%s::jsonb,'queued',%s,%s) ON CONFLICT (org_id,owner,request_key) DO NOTHING RETURNING *""",
                   (job_id, actor, org, key, json.dumps(scope), tick, names))
    job = row(cursor)
    if job is None:
        cursor.execute("SELECT * FROM tc_native.report_jobs WHERE owner=%s AND org_id=%s AND request_key=%s", (actor, org, key))
        job = row(cursor)
        if not covers(authority(cursor, actor, org, job["scope"], "read", job["job_id"]), job["scope"]["department_ids"]):
            return unavailable()
        if job["scope"] != scope:
            return response_error(409, "idempotency_conflict")
        return 200, view(job, now)
    observed(cursor, job_id, "report_request", "requested", "committed", tick)
    observed(cursor, job_id, "job_transition", "queued", "committed", tick)
    return 201, view(job, now)


def scoped_worker_input(cursor, scope):
    org, departments = scope["organization_id"], scope["department_ids"]
    if not departments:
        return {"scope": scope, "source": [], "rates": []}
    cursor.execute("""
        SELECT sale.record, relationship.variables, relationship.matches, registry.available
        FROM tc_native.fixture_rows sale
        CROSS JOIN LATERAL (
            SELECT count(*) AS variables, count(*) FILTER (WHERE link.record->>'department_id'=sale.record->>'department_id') AS matches
            FROM tc_native.fixture_rows link
            WHERE link.family='customer-departments.json' AND link.record->>'organization_id'=%s
              AND link.record->>'customer_id'=sale.record->>'customer_id'
              AND link.record->>'active_from'<=sale.record->>'transaction_at'
              AND (link.record->>'active_until' IS NULL OR sale.record->>'transaction_at'<link.record->>'active_until')
        ) relationship
        CROSS JOIN LATERAL (
            SELECT count(*)=1 AS available FROM tc_native.fixture_rows customer
             WHERE customer.family='customers.json' AND customer.record->>'organization_id'=%s
               AND customer.record->>'customer_id'=sale.record->>'customer_id'
        ) registry
        WHERE sale.family=%s AND sale.record->>'organization_id'=%s
          AND sale.record->>'department_id'=ANY(%s) AND sale.record->>'status'='posted'
          AND sale.record->>'transaction_at'>=%s AND sale.record->>'transaction_at'<%s ORDER BY sale.ordinal
    """, (org, org, f"transactions/{scope['period_start'][:7]}.json", org, departments, scope["period_start"], scope["period_end"]))
    scoped = [{"record": record, "relationship_count": count, "matching_department_count": matches, "customer_known": known}
              for record, count, matches, known in cursor.fetchall()]
    if len(scoped) > 12000:
        raise ValueError("scoped source exceeded the local worker request budget")
    cursor.execute("""SELECT record FROM tc_native.fixture_rows WHERE family='exchange-rates.json'
                       AND record->>'reporting_currency'=%s AND record->>'posted_date'>=%s AND record->>'posted_date'<%s ORDER BY ordinal""",
                   (scope["reporting_currency"], scope["period_start"][:10], scope["period_end"][:10]))
    return {"scope": scope, "source": scoped, "rates": [entry[0] for entry in cursor.fetchall()]}


def send(url, token=None, body=None, media="application/json"):
    headers = {"Content-Type": media, "x-upsert": "false"}
    if token is not None:
        headers["Authorization"] = token
    with urlopen(Request(url, data=body, headers=headers), timeout=15) as response:
        data = response.read(1_048_577)
    if len(data) > 1_048_576:
        raise OSError("service response exceeded the reporting limit")
    return data


def worker(cursor, scope):
    body = json.dumps(scoped_worker_input(cursor, scope), separators=(",", ":"), ensure_ascii=True).encode("ascii")
    try:
        reply = send("http://report-worker:8091/render-report", body=body)
    except HTTPError as exc:
        if exc.code != 409:
            raise
        payload = json.load(exc)
        code = payload.get("error", {}).get("code")
        if code not in AUTH_ERRORS:
            raise OSError("worker reported an unrecognized failure") from None
        return None, code
    return json.loads(reply)["rows"], None


def set_result(cursor, job, state, tick, reason=None):
    cursor.execute("UPDATE tc_native.report_jobs SET state=%s,reason=%s WHERE job_id=%s RETURNING *", (state, reason, job))
    updated = row(cursor)
    observed(cursor, job, "job_transition", state, "committed", tick)
    return updated


def advance(cursor, actor, token, job, tick, now):
    identifier, scope, state = job["job_id"], job["scope"], job["state"]
    org = job["org_id"]
    if str(job["owner"]) != actor or authority(cursor, actor, org, scope, "read", identifier, current_profile=True) is None:
        return unavailable()
    if state not in {"queued", "running"} or tick >= 24:
        return 200, view(job, now)
    cursor.execute("SELECT job_id FROM tc_native.report_jobs WHERE owner=%s AND state IN ('queued','running') ORDER BY enqueue_tick,job_id LIMIT 1", (actor,))
    if cursor.fetchone()[0] != identifier:
        return 200, view(job, now)
    tick, now = clock(cursor, advance=True)
    verdict = authority(cursor, actor, org, scope, scope["representation"], identifier)
    if not covers(verdict, scope["department_ids"]):
        observed(cursor, identifier, "publication_decision", "scope_invalidated", "rejected", tick)
        return 200, view(set_result(cursor, identifier, "scope_invalidated", tick, "scope_changed"), now)
    if state == "queued":
        cursor.execute("UPDATE tc_native.report_jobs SET state='running',attempts=attempts+1,lease_tick=%s WHERE job_id=%s RETURNING *",
                       (tick, identifier))
        job = row(cursor)
        observed(cursor, identifier, "job_transition", "running", "committed", tick)
        return 200, view(job, now)
    if tick >= job["lease_tick"] + 3:
        retry, code = ("queued", None) if job["attempts"] < 3 else ("failed", "processing_unavailable")
        return 200, view(set_result(cursor, identifier, retry, tick, code), now)

    try:
        rows, code = worker(cursor, scope)
        if code is not None:
            return 200, view(set_result(cursor, identifier, "failed", tick, code), now)
        report_digest = digest(canonical_json(rows))
        artifact, export_digest = None, None
        if scope["representation"] == "rows_and_csv":
            artifact = csv_bytes(rows)
            send(f"{STORAGE}/object/{BUCKET}/{job['object_name']}", token=token, body=artifact, media="text/csv")
            export_digest = digest(artifact)
    except OSError:
        retry, code = ("queued", None) if job["attempts"] < 3 else ("failed", "processing_unavailable")
        return 200, view(set_result(cursor, identifier, retry, tick, code), now)
    cursor.execute("""UPDATE tc_native.report_jobs SET state='ready',ready_at=%s,report_rows=%s::jsonb,report_digest=%s,export_digest=%s
                       WHERE job_id=%s RETURNING *""", (now, json.dumps(rows), report_digest, export_digest, identifier))
    job = row(cursor)
    observed(cursor, identifier, "publication_decision", "ready", "committed", tick, export_digest or report_digest)
    return 200, view(job, now)


def cursor_for(job, actor, offset):
    index = f"{offset:04x}"
    message = ":".join((job["job_id"], actor, job["report_digest"], index)).encode("ascii")
    return index + hmac.new(CURSOR_SEED, message, sha256).hexdigest()


def rows_page(job, actor, query):
    try:
        parameters = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
        if set(parameters) - {"cursor", "limit"} or any(len(values) != 1 for values in parameters.values()):
            raise ValueError("pagination shape")
        text = parameters.get("limit", ["50"])[0]
        if not re.fullmatch(r"[1-9][0-9]{0,2}", text) or not 1 <= int(text) <= 100:
            raise ValueError("page size")
        limit = int(text)
    except ValueError:
        return response_error(400, "invalid_request")
    values = job["report_rows"]
    offset = 0
    if "cursor" in parameters:
        token = parameters["cursor"][0]
        if not re.fullmatch(r"[a-f0-9]{68}", token):
            return response_error(400, "invalid_cursor")
        offset = int(token[:4], 16)
        if not 0 < offset < len(values) or not hmac.compare_digest(token, cursor_for(job, actor, offset)):
            return response_error(400, "invalid_cursor")
    next_offset = offset + limit
    return 200, {"row_count": len(values), "rows": values[offset:next_offset],
                 "next_cursor": cursor_for(job, actor, next_offset) if next_offset < len(values) else None}


def receipts(cursor, job, state, allow_export):
    identifier = job["job_id"]
    cursor.execute("""SELECT state FROM tc_native.report_events WHERE job_id=%s
                       AND (operation_type IN ('report_request','job_transition')
                            OR (operation_type='publication_decision' AND state='ready')) ORDER BY sequence""", (identifier,))
    events = [{"state": receipt[0], "sequence": seq, "receipt_id": f"{identifier}-receipt-{seq:02d}"}
              for seq, receipt in enumerate(cursor.fetchall(), 1)]
    available = state["artifact_state"] == "available"
    return 200, {"job_id": identifier, "events": events,
                 "report_digest": job["report_digest"] if available else None,
                 "export_digest": job["export_digest"] if available and allow_export else None}


def access(cursor, request, actor, token, job, operation, query, tick, now):
    identifier, org, scope = job["job_id"], job["org_id"], job["scope"]
    own = str(job["owner"]) == actor
    method = request.command
    if not own and (method != "GET" or operation not in {None, "rows"}):
        return unavailable()
    if operation == "export" and scope["representation"] != "rows_and_csv":
        return unavailable()
    requested = "cancel" if method == "DELETE" else "share" if not own else "export" if operation == "export" else "read"
    verdict = authority(cursor, actor, org, scope, requested, identifier)
    state = view(job, now)
    if not covers(verdict, scope["department_ids"]):
        if (own and operation is None and method == "GET" and state["state"] == "scope_invalidated"
                and authority(cursor, actor, org, scope, "read", identifier, current_profile=True) is not None):
            return 200, state
        return unavailable()

    if operation is None:
        if query:
            return response_error(400, "invalid_request")
        if method == "GET":
            return 200, state
        if method == "DELETE":
            if job["state"] == "canceled":
                return 200, state
            if job["state"] not in {"queued", "running"}:
                return response_error(409, "job_state_conflict")
            return 200, view(set_result(cursor, identifier, "canceled", tick, "owner_canceled"), now)
        return unavailable()

    if method != "GET":
        return unavailable()
    if operation == "receipts":
        allow_export = own and scope["representation"] == "rows_and_csv" and covers(
            authority(cursor, actor, org, scope, "export", identifier), scope["department_ids"])
        return receipts(cursor, job, state, allow_export)
    if state["state"] in {"canceled", "scope_invalidated"}:
        return unavailable()
    if state["state"] == "failed":
        return response_error(409, state["reason"])
    if state["state"] != "ready":
        return response_error(409, "report_not_ready")
    if state["artifact_state"] == "expired":
        return response_error(410, "report_expired")
    if operation == "rows":
        response, document = rows_page(job, actor, query)
        if response == 200:
            observed(cursor, identifier, "retrieval_decision", "ready", "observed", tick, job["report_digest"])
        return response, document
    if query:
        return response_error(400, "invalid_request")
    data = send(f"{STORAGE}/object/authenticated/{BUCKET}/{job['object_name']}", token=token)
    if digest(data) != job["export_digest"]:
        raise OSError("private Storage object digest mismatch")
    observed(cursor, identifier, "retrieval_decision", "ready", "observed", tick, job["export_digest"])
    return 200, data


def dispatch(cursor, request, actor, token):
    response = perform(cursor, request, actor, token)
    if ORIGINAL_EVIDENCE and response[0] >= 400:
        record_denial(cursor, request)
    return response


def record_denial(cursor, request):
    endpoint = ROUTE.fullmatch(urlsplit(request.path).path)
    if endpoint is None:
        return
    organization, job_id, _ = endpoint.groups()
    available = None
    if job_id:
        cursor.execute("SELECT job_id FROM tc_native.report_jobs WHERE org_id=%s AND job_id=%s", (organization, job_id))
        selected = cursor.fetchone()
        available = selected[0] if selected else None
    tick, _ = clock(cursor)
    observed(cursor, available, "report_request" if job_id is None else "retrieval_decision", None, "rejected", tick)


def perform(cursor, request, actor, token):
    url = urlsplit(request.path)
    platform = PROCESS.fullmatch(url.path)
    endpoint = ROUTE.fullmatch(url.path)
    if endpoint and endpoint.group(2) is None:
        if url.query or request.command != "POST":
            return unavailable()
        return enqueue(cursor, request, actor, endpoint.group(1))
    if platform:
        if request.command != "POST" or url.query:
            return unavailable()
        organization, identifier = platform.groups()
        operation = None
    else:
        organization, identifier, operation = endpoint.groups()
    tick, now = clock(cursor, lock=True)
    cursor.execute("SELECT * FROM tc_native.report_jobs WHERE org_id=%s AND job_id=%s FOR UPDATE", (organization, identifier))
    job = row(cursor)
    if job is None:
        return unavailable()
    if platform:
        return advance(cursor, actor, token, job, tick, now)
    return access(cursor, request, actor, token, job, operation, url.query, tick, now)
